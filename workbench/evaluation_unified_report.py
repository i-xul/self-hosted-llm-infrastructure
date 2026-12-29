"""Unified local benchmark and coding self-repair reporting.

Read existing benchmark evidence without generating model responses
or executing candidate source code.
"""

import argparse
import hashlib
import json
import math
import statistics

from datetime import datetime, timezone
from pathlib import Path

from workbench.evaluation_checkpoint import (
    checkpoint_summary,
    read_job_results,
)

from workbench.evaluation_repair import digest_json


SCHEMA_VERSION = 1

QUICK_JOBS = (
    "prompt:finnish:r1:off",
    "prompt:python:r1:off",
    "prompt:reasoning:r1:off",
    "coding:service-config-validation:r1:off",
)

CODING_JOB = QUICK_JOBS[-1]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_json(path):
    return json.loads(
        Path(path).read_text(encoding="utf-8")
    )


def file_sha256(path):
    digest = hashlib.sha256()

    with Path(path).open("rb") as file:
        while chunk := file.read(1024 * 1024):
            digest.update(chunk)

    return digest.hexdigest()


def valid_digest(value):
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(character in "0123456789abcdef"
                for character in value)
    )


def numeric(value):
    return (
        type(value) in (int, float)
        and math.isfinite(value)
        and value >= 0
    )


def generation_speed(response):
    tokens = response.get("eval_count")
    duration = response.get("eval_duration")

    if (
        type(tokens) is not int
        or tokens < 0
        or not numeric(duration)
        or duration == 0
    ):
        return None

    return round(tokens * 1_000_000_000 / duration, 3)


def numeric_summary(values):
    values = [
        value for value in values
        if numeric(value)
    ]

    if not values:
        return {
            "count": 0,
            "mean": None,
            "median": None,
            "minimum": None,
            "maximum": None,
        }

    return {
        "count": len(values),
        "mean": round(statistics.mean(values), 3),
        "median": round(statistics.median(values), 3),
        "minimum": min(values),
        "maximum": max(values),
    }


def validate_tokens(measurement, actual):
    predicted = measurement["tokens"]

    require(
        type(predicted) is int and predicted > 0,
        "Invalid predicted token count.",
    )

    require(
        type(actual) is int and actual > 0,
        "Invalid actual token count.",
    )

    require(
        type(measurement["ollama_prompt_tokens"]) is int
        and predicted == actual
        and actual == measurement["ollama_prompt_tokens"]
        and measurement["exact_match"] is True,
        "Tokenizer token mismatch.",
    )

    margin = measurement["margin"]

    require(
        type(margin) is int
        and margin >= 0
        and measurement["input_bound"] == predicted + margin,
        "Invalid tokenizer input bound.",
    )

    return {
        "predicted_tokens": predicted,
        "actual_tokens": actual,
        "absolute_difference": abs(predicted - actual),
        "margin": margin,
        "input_bound": measurement["input_bound"],
    }


def validate_evaluation(evaluation):
    total = evaluation["total_tests"]
    passed = evaluation["passed"]
    failed = evaluation["failed"]
    errors = evaluation["errors"]

    require(
        all(
            type(value) is int and value >= 0
            for value in (total, passed, failed, errors)
        ),
        "Invalid acceptance counters.",
    )

    require(
        total > 0 and passed + failed + errors == total,
        "Inconsistent acceptance counters.",
    )

    rows = evaluation["test_results"]

    results = {
        row["test"]: row["status"]
        for row in rows
    }

    require(
        len(rows) == total and len(results) == total,
        "Duplicate or missing acceptance tests.",
    )

    require(
        all(
            status in {"ok", "FAIL", "ERROR"}
            for status in results.values()
        ),
        "Unknown acceptance result status.",
    )

    require(
        sum(value == "ok" for value in results.values()) == passed
        and sum(value == "FAIL" for value in results.values()) == failed
        and sum(value == "ERROR" for value in results.values()) == errors,
        "Acceptance result counts do not match test records.",
    )

    require(
        evaluation["accepted"] is (passed == total),
        "Inconsistent acceptance decision.",
    )

    return results


def compare_evaluations(original, repaired):
    before = validate_evaluation(original)
    after = validate_evaluation(repaired)

    require(
        set(before) == set(after),
        "Acceptance test selection changed.",
    )

    gained = sorted(
        name for name in before
        if before[name] != "ok" and after[name] == "ok"
    )

    regressed = sorted(
        name for name in before
        if before[name] == "ok" and after[name] != "ok"
    )

    unchanged_failures = sorted(
        name for name in before
        if before[name] != "ok" and after[name] != "ok"
    )

    total = original["total_tests"]
    initial = original["passed"]
    final = repaired["passed"]

    return {
        "total_tests": total,
        "baseline_passed": initial,
        "repair_passed": final,
        "improvement": final - initial,
        "baseline_pass_rate": round(100 * initial / total, 2),
        "repair_pass_rate": round(100 * final / total, 2),
        "percentage_point_change": round(
            100 * (final - initial) / total,
            2,
        ),
        "gained_tests": gained,
        "regressed_tests": regressed,
        "remaining_failures": unchanged_failures,
        "baseline_errors": original["errors"],
        "repair_errors": repaired["errors"],
        "baseline_failures": original["failed"],
        "repair_failures": repaired["failed"],
        "accepted": repaired["accepted"],
    }


def validate_acceptance(document, model, candidate):
    require(
        document["model"] == model,
        "Acceptance model mismatch.",
    )

    require(
        valid_digest(candidate)
        and document["candidate_sha256"] == candidate,
        "Acceptance candidate identity mismatch.",
    )

    require(
        document["candidate_executed"] is True,
        "Acceptance candidate was not executed.",
    )

    require(
        document["cloud_api_requests"] == 0,
        "Unexpected cloud request.",
    )

    evaluation = document["evaluation"]

    require(
        evaluation["execution_environment"] == "docker",
        "Unexpected acceptance execution environment.",
    )

    validate_evaluation(evaluation)

    return evaluation


def quick_report(directory):
    directory = Path(directory)
    checkpoint = directory / "checkpoint.sqlite3"

    summary = checkpoint_summary(checkpoint)

    require(
        summary == {
            "total": 4,
            "pending": 0,
            "running": 0,
            "completed": 4,
            "failed": 0,
            "skipped": 0,
        },
        "Quick evaluation is incomplete.",
    )

    validation = load_json(
        directory / "tokenizer-coding-validation.json"
    )

    resume = load_json(
        directory / "tokenizer-resume-validation.json"
    )

    require(
        validation["previous_results_preserved"] is True
        and resume["original_result_preserved"] is True
        and resume["changed_binding_rejected"] is True,
        "Invalid checkpoint resume evidence.",
    )

    identity = validation["model_identity"]
    binding = validation["tokenizer_binding"]

    require(
        identity == resume["model_identity"]
        and binding == resume["tokenizer_binding"],
        "Checkpoint evidence identity mismatch.",
    )

    records = read_job_results(checkpoint)

    require(
        len(records) == len(QUICK_JOBS)
        and {row["job_id"] for row in records} == set(QUICK_JOBS),
        "Unexpected Quick evaluation inventory.",
    )

    indexed = {
        row["job_id"]: row for row in records
    }

    jobs = []

    for job_id in QUICK_JOBS:
        row = indexed[job_id]

        require(
            row["status"] == "completed"
            and row["attempts"] == 1,
            f"Unexpected execution history: {job_id}",
        )

        result = row["result"]
        response = result["response"]
        measurement = response["input_token_measurement"]

        require(
            result["model_identity"] == identity,
            "Model identity changed within benchmark.",
        )

        require(
            result["resource_profile_source"] == "workload_registry",
            "Unexpected resource profile source.",
        )

        for key, value in binding.items():
            require(
                measurement[key] == value,
                "Tokenizer evidence changed.",
            )

        tokens = validate_tokens(
            measurement,
            response["prompt_eval_count"],
        )

        duration = result["client_duration_seconds"]

        require(
            numeric(duration),
            "Invalid client duration.",
        )

        require(
            type(response["eval_count"]) is int
            and response["eval_count"] >= 0,
            "Invalid generated token count.",
        )

        jobs.append({
            "job_id": job_id,
            "attempts": row["attempts"],
            "answer_complete": result["answer_complete"],
            "quality_status": result["quality_status"],
            "generated_tokens": response["eval_count"],
            "generation_tokens_per_second":
                generation_speed(response),
            "client_duration_seconds": duration,
            "finish_reason": response.get("done_reason"),
            "candidate_sha256": result.get("candidate_sha256"),
            "tokenizer": tokens,
            "workload_profile_sha256":
                result["workload_profile_sha256"],
        })

    require(
        len({
            job["workload_profile_sha256"]
            for job in jobs
        }) == 1,
        "Workload profile changed within benchmark.",
    )

    acceptance = load_json(
        directory / "tokenizer-coding-acceptance.json"
    )

    coding = indexed[CODING_JOB]["result"]

    require(
        acceptance == validation["acceptance"],
        "Coding acceptance evidence mismatch.",
    )

    require(
        acceptance["model_identity"] == identity,
        "Coding acceptance model identity mismatch.",
    )

    evaluation = validate_acceptance(
        acceptance,
        identity["model"],
        coding["candidate_sha256"],
    )

    return {
        "model": identity["model"],
        "model_identity": identity,
        "profile": "quick",
        "checkpoint": str(checkpoint),
        "checkpoint_sha256": file_sha256(checkpoint),
        "progress": summary,
        "jobs": jobs,
        "tokenizer_binding": binding,
        "completed_answers": sum(
            job["answer_complete"] is True for job in jobs
        ),
        "total_prompt_tokens": sum(
            job["tokenizer"]["actual_tokens"] for job in jobs
        ),
        "total_generated_tokens": sum(
            job["generated_tokens"] for job in jobs
        ),
        "exact_tokenizer_matches": sum(
            job["tokenizer"]["absolute_difference"] == 0
            for job in jobs
        ),
        "generation_speed_summary": numeric_summary(
            job["generation_tokens_per_second"] for job in jobs
        ),
        "client_duration_summary": numeric_summary(
            job["client_duration_seconds"] for job in jobs
        ),
        "total_client_duration_seconds": round(sum(
            job["client_duration_seconds"] for job in jobs
        ), 3),
        "coding_acceptance": {
            "passed": evaluation["passed"],
            "total_tests": evaluation["total_tests"],
            "errors": evaluation["errors"],
            "failed": evaluation["failed"],
            "accepted": evaluation["accepted"],
            "candidate_sha256": coding["candidate_sha256"],
            "acceptance_tests_sha256":
                acceptance["acceptance_tests_sha256"],
        },
    }


def repair_report(benchmark):
    benchmark = Path(benchmark)
    directory = benchmark / "tokenizer-self-repair"

    generated = load_json(directory / "comparison.json")

    comparisons = load_json(
        directory / "acceptance-validation" / "comparison.json"
    )

    require(
        len(generated) > 0
        and len(generated) == len(comparisons)
        and len({row["model"] for row in generated}) == len(generated)
        and {row["model"] for row in generated}
        == {row["model"] for row in comparisons},
        "Invalid repair comparison inventory.",
    )

    results = []

    for item in generated:
        model = item["model"]

        require(
            "/" not in model
            and chr(92) not in model
            and ".." not in model,
            "Unexpected model identifier.",
        )

        slug = model.replace(":", "-")

        original = load_json(
            benchmark / "acceptance-validation" / (slug + ".json")
        )

        repaired = load_json(
            directory / "acceptance-validation" / (slug + ".json")
        )

        parent = item["parent"]

        require(
            item["repair_kind"] == "self_repair"
            and item["repair_model"] == model
            and item["source_model"] == model,
            "Invalid self-repair relationship.",
        )

        require(
            item["repair_model_identity"]
            == original["model_identity"]
            == repaired["model_identity"],
            "Repair model identity mismatch.",
        )

        require(
            parent["acceptance_sha256"] == digest_json(original),
            "Repair parent acceptance mismatch.",
        )

        require(
            original["acceptance_tests_sha256"]
            == repaired["acceptance_tests_sha256"],
            "Repair acceptance test identity changed.",
        )

        require(
            item["cloud_api_requests"] == 0,
            "Unexpected repair cloud request.",
        )

        before = validate_acceptance(
            original, model, parent["candidate_sha256"]
        )

        after = validate_acceptance(
            repaired, model, item["candidate_sha256"]
        )

        comparison = compare_evaluations(before, after)

        saved = next(
            row for row in comparisons if row["model"] == model
        )

        for key in (
            "baseline_passed",
            "repair_passed",
            "improvement",
            "gained_tests",
            "regressed_tests",
            "accepted",
        ):
            require(
                saved[key] == comparison[key],
                f"Stored repair comparison mismatch: {key}",
            )

        checkpoint = directory / (slug + ".sqlite3")

        records = [
            row for row in read_job_results(checkpoint)
            if row["status"] == "completed"
        ]

        require(
            len(records) == 1
            and records[0]["job_id"] == CODING_JOB,
            "Unexpected repair checkpoint jobs.",
        )

        result = records[0]["result"]
        response = result["response"]

        require(
            result["candidate_sha256"] == item["candidate_sha256"]
            and result["model_identity"] == item["repair_model_identity"],
            "Repair checkpoint identity mismatch.",
        )

        measurement = response["input_token_measurement"]

        require(
            measurement == item["input_token_measurement"],
            "Repair tokenizer evidence mismatch.",
        )

        tokens = validate_tokens(
            measurement,
            response["prompt_eval_count"],
        )

        results.append({
            "model": model,
            "model_identity": item["repair_model_identity"],
            "original_candidate_sha256": parent["candidate_sha256"],
            "repair_candidate_sha256": item["candidate_sha256"],
            "acceptance_tests_sha256":
                original["acceptance_tests_sha256"],
            "candidate_changed":
                parent["candidate_sha256"] != item["candidate_sha256"],
            "feedback_mode": item["repair_feedback_mode"],
            "generated_tokens": response["eval_count"],
            "client_duration_seconds":
                result["client_duration_seconds"],
            "generation_tokens_per_second":
                generation_speed(response),
            "tokenizer": tokens,
            "checkpoint": str(checkpoint),
            "checkpoint_sha256": file_sha256(checkpoint),
            **comparison,
        })

    return results


def build_report(benchmark, quick_directory):
    quick = quick_report(quick_directory)
    repairs = repair_report(benchmark)

    for item in repairs:
        if item["model"] == quick["model"]:
            item["matches_quick_candidate"] = (
                item["original_candidate_sha256"]
                == quick["coding_acceptance"]["candidate_sha256"]
                and item["model_identity"] == quick["model_identity"]
                and item["acceptance_tests_sha256"]
                == quick["coding_acceptance"]["acceptance_tests_sha256"]
            )
        else:
            item["matches_quick_candidate"] = False

    return {
        "schema_version": SCHEMA_VERSION,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "quick_evaluation": quick,
        "self_repairs": repairs,
        "repair_summary": {
            "models": len(repairs),
            "improved_models": sum(
                row["improvement"] > 0 for row in repairs
            ),
            "unchanged_models": sum(
                row["improvement"] == 0 for row in repairs
            ),
            "regressed_models": sum(
                row["improvement"] < 0 for row in repairs
            ),
            "fully_accepted_models": sum(
                row["accepted"] for row in repairs
            ),
            "gained_tests": sum(
                len(row["gained_tests"]) for row in repairs
            ),
            "regressed_tests": sum(
                len(row["regressed_tests"]) for row in repairs
            ),
        },
        "report_generation": {
            "new_model_generations": 0,
            "candidate_executions": 0,
            "cloud_api_requests": 0,
        },
    }


def metric(value, decimals=2):
    if value is None:
        return "N/A"

    return f"{value:.{decimals}f}"


def render_markdown(report):
    quick = report["quick_evaluation"]
    coding = quick["coding_acceptance"]
    summary = report["repair_summary"]

    lines = [
        "# Unified Local Model Evaluation",
        "",
        f"Generated: {report['created_utc']}",
        "",
        "## Quick Evaluation",
        "",
        f"- Model: {quick['model']}",
        f"- Ollama: {quick['model_identity']['ollama_version']}",
        f"- Model digest: {quick['model_identity']['digest']}",
        f"- Completed jobs: {quick['progress']['completed']}/4",
        f"- Complete answers: {quick['completed_answers']}/4",
        f"- Exact tokenizer matches: {quick['exact_tokenizer_matches']}/4",
        f"- Input tokens: {quick['total_prompt_tokens']}",
        f"- Generated tokens: {quick['total_generated_tokens']}",
        f"- Total client duration: {quick['total_client_duration_seconds']} s",
        "",
        "## Benchmark Performance",
        "",
        "| Job | Input | Output | Tokens/s | Client time (s) | Complete |",
        "|---|---:|---:|---:|---:|---|",
    ]

    for job in quick["jobs"]:
        lines.append(
            f"| {job['job_id']} "
            f"| {job['tokenizer']['actual_tokens']} "
            f"| {job['generated_tokens']} "
            f"| {metric(job['generation_tokens_per_second'])} "
            f"| {metric(job['client_duration_seconds'])} "
            f"| {job['answer_complete']} |"
        )

    lines.extend([
        "",
        "## Tokenizer Accuracy",
        "",
        "| Job | Predicted | Actual | Absolute difference |",
        "|---|---:|---:|---:|",
    ])

    for job in quick["jobs"]:
        tokens = job["tokenizer"]

        lines.append(
            f"| {job['job_id']} "
            f"| {tokens['predicted_tokens']} "
            f"| {tokens['actual_tokens']} "
            f"| {tokens['absolute_difference']} |"
        )

    lines.extend([
        "",
        "## Coding Acceptance",
        "",
        f"- Passed: {coding['passed']}/{coding['total_tests']}",
        f"- Failures: {coding['failed']}",
        f"- Errors: {coding['errors']}",
        f"- Accepted: {coding['accepted']}",
        f"- Candidate SHA256: {coding['candidate_sha256']}",
        "",
        "## Self-Repair Comparison",
        "",
        "| Model | Before | After | Change | Gained | Regressed | Accepted |",
        "|---|---:|---:|---:|---:|---:|---|",
    ])

    for row in report["self_repairs"]:
        lines.append(
            f"| {row['model']} "
            f"| {row['baseline_passed']}/{row['total_tests']} "
            f"| {row['repair_passed']}/{row['total_tests']} "
            f"| {row['improvement']:+d} "
            f"| {len(row['gained_tests'])} "
            f"| {len(row['regressed_tests'])} "
            f"| {row['accepted']} |"
        )

    lines.extend([
        "",
        "## Self-Repair Performance",
        "",
        "| Model | Input | Output | Tokens/s | Duration (s) | Feedback |",
        "|---|---:|---:|---:|---:|---|",
    ])

    for row in report["self_repairs"]:
        lines.append(
            f"| {row['model']} "
            f"| {row['tokenizer']['actual_tokens']} "
            f"| {row['generated_tokens']} "
            f"| {metric(row['generation_tokens_per_second'])} "
            f"| {metric(row['client_duration_seconds'])} "
            f"| {row['feedback_mode']} |"
        )

    for row in report["self_repairs"]:
        lines.extend([
            "",
            f"### {row['model']}",
            "",
            f"- Original SHA256: {row['original_candidate_sha256']}",
            f"- Repaired SHA256: {row['repair_candidate_sha256']}",
            f"- Candidate changed: {row['candidate_changed']}",
            f"- Matches Quick candidate: {row['matches_quick_candidate']}",
            f"- Original pass rate: {row['baseline_pass_rate']}%",
            f"- Repaired pass rate: {row['repair_pass_rate']}%",
            "",
            "#### Newly passing tests",
            "",
        ])

        lines.extend(
            [f"- {name}" for name in row["gained_tests"]]
            or ["- None"]
        )

        lines.extend(["", "#### Regressions", ""])

        lines.extend(
            [f"- {name}" for name in row["regressed_tests"]]
            or ["- None"]
        )

        lines.extend(["", "#### Persistently unsuccessful tests", ""])

        lines.extend(
            [f"- {name}" for name in row["remaining_failures"]]
            or ["- None"]
        )

    lines.extend([
        "",
        "## Summary",
        "",
        f"- Improved models: {summary['improved_models']}/{summary['models']}",
        f"- Unchanged models: {summary['unchanged_models']}",
        f"- Regressed models: {summary['regressed_models']}",
        f"- Fully accepted models: {summary['fully_accepted_models']}",
        f"- Newly passing tests: {summary['gained_tests']}",
        f"- Regressed tests: {summary['regressed_tests']}",
        "",
        "## Methodology and Limitations",
        "",
        "- Quick evaluation and self-repair evidence originate from separate runs.",
        "- A matching candidate digest establishes identical candidate contents.",
        "- Completed generation does not establish answer correctness.",
        "- Prompt response quality requires separate manual evaluation.",
        "- Generation speed excludes model loading and prompt processing.",
        "- Client duration may include model loading and resource checks.",
        "- Tokenizer accuracy applies only to the evaluated inputs and identities.",
        "- Coding quality is measured using one diagnostic acceptance suite.",
        "- One repair attempt per model is insufficient for general rankings.",
        "- Report generation performs no new inference or candidate execution.",
    ])

    return "\n".join(lines).rstrip() + "\n"


def main():
    parser = argparse.ArgumentParser(
        description="Build a unified report from saved benchmark evidence."
    )

    parser.add_argument("--benchmark", type=Path, required=True)
    parser.add_argument("--quick-directory", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)

    args = parser.parse_args()

    if args.output.exists():
        parser.error("Output directory already exists.")

    report = build_report(
        args.benchmark,
        args.quick_directory,
    )

    markdown = render_markdown(report)

    args.output.mkdir(parents=True, exist_ok=False)

    json_path = args.output / "unified-evaluation.json"
    md_path = args.output / "unified-evaluation.md"

    json_path.write_text(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        ) + "\n",
        encoding="utf-8",
    )

    md_path.write_text(
        markdown,
        encoding="utf-8",
        newline="\n",
    )

    print("JSON report:", json_path)
    print("Markdown report:", md_path)
    print(json.dumps(report["repair_summary"], indent=2))


if __name__ == "__main__":
    main()
