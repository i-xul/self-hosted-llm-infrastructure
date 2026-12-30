"""Profile-aware, read-only benchmark and repair evidence reports."""

import argparse
import json
from collections import Counter
from pathlib import Path

from workbench.evaluation_catalog import build_plan
from workbench.evaluation_coding import (
    coding_candidate_metadata, expected_test_names, read_fixture, sha256,
)
from workbench.evaluation_repair import digest_json
from workbench.evaluation_report import STATUSES, cell, read_checkpoint
from workbench.evaluation_unified_report import (
    compare_evaluations, generation_speed, numeric, numeric_summary,
    require, valid_digest, validate_acceptance, validate_tokens,
)


def verified_snapshot(root, catalog, checkpoint):
    plan, digest, records = read_checkpoint(checkpoint)
    expected = build_plan(root, catalog, plan["model"], plan["profile"])
    require(all(plan.get(k) == v for k, v in expected.items()),
            "Checkpoint catalog or profile mismatch.")
    require(len(records) == expected["job_count"], "Job count mismatch.")
    return plan, digest, records


def job_metrics(plan, record, *, repair=False):
    job = record["job"]
    result = record["result"] or {}
    row = {
        **job, "status": record["status"], "attempts": record["attempts"],
        "answer_complete": None, "quality_status": None,
        "input_tokens": None, "generated_tokens": None,
        "generation_speed": None, "client_seconds": None,
        "tokenizer": None, "candidate_sha256": None, "finish_reason": None,
        "error": result.get("error"), "acceptance": None,
        "skip_reason": result.get("skip_reason"),
        "thinking_observed": result.get("thinking_observed"),
        "input_budget_method": result.get("input_budget_method"),
    }
    require(type(row["attempts"]) is int and row["attempts"] >= 0,
            "Invalid attempt count.")
    settings = plan.get("execution_settings", {})
    policy = settings.get("thinking_policy")
    if record["status"] == "skipped" and policy is not None and job["thinking"]:
        require(policy.get("supports_thinking") is False
                and result.get("skip_reason") == "model_does_not_support_thinking"
                and result.get("supports_thinking") is False
                and result.get("model_identity") == plan["model_identity"]
                and result.get("job") == job,
                "Invalid thinking skip evidence.")
    if record["status"] != "completed":
        return row

    identity = plan.get("model_identity")
    require(isinstance(identity, dict)
            and identity.get("model") == plan["model"]
            and valid_digest(identity.get("digest"))
            and result.get("model") == plan["model"]
            and result.get("model_identity") == identity
            and result.get("job") == job,
            "Completed result identity mismatch.")
    require(row["attempts"] >= 1, "Missing execution attempt.")
    response = result["response"]
    require(response.get("done") is True
            and isinstance(response.get("response"), str),
            "Invalid completed response.")
    require(type(result.get("answer_complete")) is bool,
            "Unknown answer completion.")
    require(bool(result.get("repair_kind")) == repair,
            "Baseline and repair evidence mixed.")

    thinking_job = job["thinking"] and policy is not None
    if thinking_job:
        require(policy.get("supports_thinking") is True
                and result.get("thinking_requested") is True
                and type(result.get("thinking_observed")) is bool
                and result.get("thinking_observed")
                == bool(response.get("thinking", "").strip())
                and result.get("input_budget_method") == policy["input_budget_method"],
                "Thinking output evidence mismatch.")
    profile_hash = (policy["workload_profile_sha256"] if thinking_job
                    else settings.get("workload_profile_sha256"))
    if profile_hash is not None:
        require(valid_digest(profile_hash)
                and result.get("workload_profile_sha256") == profile_hash
                and result.get("resource_profile_source") == "workload_registry",
                "Workload profile mismatch.")

    binding = None if thinking_job else settings.get("tokenizer_binding")
    measurement = response.get("input_token_measurement")
    actual = response.get("prompt_eval_count")
    if thinking_job:
        require(measurement is None, "Thinking-off tokenizer evidence reused.")
    if binding is not None:
        require(isinstance(measurement, dict)
                and all(measurement.get(k) == v for k, v in binding.items()),
                "Tokenizer binding mismatch.")
    if measurement is not None:
        row["tokenizer"] = {
            **validate_tokens(measurement, actual),
            "checkpoint_bound": binding is not None,
        }

    for key, value in (
        ("input_tokens", actual),
        ("generated_tokens", response.get("eval_count")),
    ):
        require(value is None or (type(value) is int and value >= 0),
                "Invalid token count.")
        row[key] = value

    duration = result.get("client_duration_seconds")
    require(duration is None or numeric(duration), "Invalid client duration.")
    row.update(
        answer_complete=result["answer_complete"],
        quality_status=result.get("quality_status"),
        generation_speed=generation_speed(response),
        client_seconds=duration,
        candidate_sha256=result.get("candidate_sha256"),
        finish_reason=response.get("done_reason"),
    )
    return row


def verify_receipt(root, cases, plan, digest, record, receipt):
    job = record["job"]
    result = record["result"] or {}
    candidate = result.get("candidate_sha256")
    require(record["status"] == "completed" and job["kind"] == "coding"
            and valid_digest(candidate)
            and result.get("candidate_executed") is False
            and result.get("quality_status") in
                {"review_required", "unchanged_candidate"},
            "No reviewable coding candidate.")
    require(receipt.get("job_id") == job["job_id"]
            and receipt.get("checkpoint_plan_sha256") == digest
            and receipt.get("model_identity") == plan["model_identity"],
            "Acceptance receipt plan or job mismatch.")
    metadata = coding_candidate_metadata(result["response"], job["case_id"])
    require(metadata["candidate_sha256"] == candidate
            and metadata.get("source_sha256") == result.get("source_sha256"),
            "Candidate content mismatch.")
    source = read_fixture(root, cases[job["case_id"]], "test_acceptance.py")
    require(receipt["acceptance_tests_sha256"] == sha256(source),
            "Acceptance fixture mismatch.")
    evaluation = validate_acceptance(receipt, plan["model"], candidate)
    require(evaluation.get("candidate_sha256") == candidate
            and set(expected_test_names(source))
                == {item["test"] for item in evaluation["test_results"]},
            "Acceptance candidate or test inventory mismatch.")
    require(evaluation.get("exit_code") == (0 if evaluation["accepted"] else 1),
            "Acceptance exit code mismatch.")
    return evaluation


def summarize(rows):
    completed = [row for row in rows if row["status"] == "completed"]
    states = Counter(row["status"] for row in rows)

    def total(key):
        values = [row[key] for row in completed if numeric(row[key])]
        return round(sum(values), 3) if values else None
    return {
        "total": len(rows),
        **{status: states[status] for status in STATUSES},
        "complete_answers": sum(row["answer_complete"] is True for row in completed),
        "thinking_output_observed": sum(row["thinking_observed"] is True for row in completed),
        "exact_tokenizer_matches": sum(row["tokenizer"] is not None for row in completed),
        "total_input_tokens": total("input_tokens"),
        "total_generated_tokens": total("generated_tokens"),
        "total_client_seconds": total("client_seconds"),
        "input_tokens": numeric_summary(row["input_tokens"] for row in completed),
        "generated_tokens": numeric_summary(row["generated_tokens"] for row in completed),
        "generation_speed": numeric_summary(row["generation_speed"] for row in completed),
        "client_seconds": numeric_summary(row["client_seconds"] for row in completed),
        "coding_reviewed": sum(row["acceptance"] is not None for row in completed),
        "coding_accepted": sum(
            row["acceptance"] is not None and row["acceptance"]["accepted"]
            for row in completed
        ),
    }


def build_profile_report(root, catalog, checkpoint, *, acceptance=(),
                         repairs=(), dataset_kind="unspecified"):
    require(dataset_kind in {"live", "simulation", "unspecified"},
            "Invalid dataset kind.")
    plan, digest, records = verified_snapshot(root, catalog, checkpoint)
    cases = {case["id"]: case for case in catalog["cases"]}
    indexed = {rec["job_id"]: rec for rec in records}
    jobs = {key: job_metrics(plan, rec) for key, rec in indexed.items()}
    receipts = {}
    for receipt in acceptance:
        key = receipt["job_id"]
        require(key in indexed and key not in receipts,
                "Unknown or duplicate acceptance receipt.")
        evaluation = verify_receipt(root, cases, plan, digest, indexed[key], receipt)
        receipts[key] = receipt
        jobs[key]["acceptance"] = {
            k: evaluation[k] for k in ("passed", "total_tests", "failed", "errors", "accepted")
        }

    repair_rows = []
    targets = set()
    for repair_checkpoint, receipt in repairs:
        other, other_digest, other_records = verified_snapshot(root, catalog, repair_checkpoint)
        generated = [row for row in other_records if row["status"] == "completed"]
        require(len(generated) == 1 and other == plan and other_digest == digest,
                "Unexpected self-repair checkpoint plan or results.")
        record = generated[0]
        key = record["job_id"]
        require(key in receipts and key not in targets, "Unknown or duplicate repair target.")
        original = receipts[key]
        result = record["result"]
        parent = result["repair_parent"]
        require(result.get("repair_kind") == "self_repair"
                and parent["job_id"] == key
                and parent["checkpoint_plan_sha256"] == digest
                and parent["acceptance_sha256"] == digest_json(original)
                and parent["candidate_sha256"] == original["candidate_sha256"]
                and parent["passed"] == original["evaluation"]["passed"]
                and parent["total_tests"] == original["evaluation"]["total_tests"]
                and parent["source_model"] == plan["model"]
                and parent["source_model_identity"] == plan["model_identity"],
                "Repair parent identity mismatch.")
        row = job_metrics(other, record, repair=True)
        row["candidate_changed"] = (
            row["candidate_sha256"] != parent["candidate_sha256"]
            if row["candidate_sha256"] is not None else None
        )
        row["baseline_passed"] = original["evaluation"]["passed"]
        row["total_tests"] = original["evaluation"]["total_tests"]
        row["comparison"] = None
        if receipt is not None:
            evaluation = verify_receipt(root, cases, other, other_digest, record, receipt)
            row["comparison"] = compare_evaluations(original["evaluation"], evaluation)
        repair_rows.append(row)
        targets.add(key)

    rows = list(jobs.values())
    comparisons = [r["comparison"] for r in repair_rows if r["comparison"] is not None]
    return {
        "schema_version": 1, "dataset_kind": dataset_kind,
        "model": plan["model"], "profile": plan["profile"],
        "model_identity": plan.get("model_identity"),
        "plan_sha256": digest, "catalog_sha256": plan["catalog_sha256"],
        "progress": summarize(rows),
        "conditional_jobs": summarize([row for row in rows if row["conditional"]]),
        "groups": {
            case_id + (":on" if thinking else ":off"): summarize([
                row for row in rows if row["case_id"] == case_id and row["thinking"] == thinking
            ])
            for case_id, thinking in sorted({(row["case_id"], row["thinking"]) for row in rows})
        },
        "jobs": rows, "self_repairs": repair_rows,
        "repair_summary": {
            "generated": len(repair_rows), "evaluated": len(comparisons),
            "gained_tests": sum(len(c["gained_tests"]) for c in comparisons),
            "regressed_tests": sum(len(c["regressed_tests"]) for c in comparisons),
            "fully_accepted": sum(c["accepted"] for c in comparisons),
        },
        "report_generation": {
            "new_model_generations": 0, "candidate_executions": 0, "cloud_api_requests": 0,
        },
    }


def render_markdown(report):
    progress = report["progress"]
    lines = [
        "# Profile-aware Model Evaluation",
        "",
        f"- Model: {report['model']}",
        f"- Profile: {report['profile']}",
        f"- Dataset: {report['dataset_kind']}",
        f"- Plan SHA256: {report['plan_sha256']}",
        f"- Completed jobs: {progress['completed']}/{progress['total']}",
        f"- Complete answers: {progress['complete_answers']}/{progress['completed']}",
        f"- Exact tokenizer matches: {progress['exact_tokenizer_matches']}/{progress['completed']}",
        f"- Pending/running/failed/skipped: {progress['pending']}/{progress['running']}/{progress['failed']}/{progress['skipped']}",
        f"- Total measured input tokens: {cell(progress['total_input_tokens'])}",
        f"- Total measured generated tokens: {cell(progress['total_generated_tokens'])}",
        f"- Total measured client seconds: {cell(progress['total_client_seconds'])}",
        f"- Conditional jobs pending: {report['conditional_jobs']['pending']}",
        f"- Conditional jobs skipped: {report['conditional_jobs']['skipped']}",
        f"- Thinking output observed: {report['conditional_jobs']['thinking_output_observed']}",
        f"- Coding candidates tested: {progress['coding_reviewed']}",
        f"- Coding candidates accepted: {progress['coding_accepted']}",
        "", "## Case and thinking-mode summary", "",
        "| Case/mode | Completed | Complete answers | Mean tokens/s | Mean seconds |",
        "|---|---:|---:|---:|---:|",
    ]

    def table_row(*values):
        return "| " + " | ".join(cell(value) for value in values) + " |"

    for key, group in report["groups"].items():
        lines.append(table_row(
            key, f"{group['completed']}/{group['total']}",
            group["complete_answers"], group["generation_speed"]["mean"],
            group["client_seconds"]["mean"],
        ))
    lines.extend(["", "## Jobs", "",
                  "| Job | Status | Input | Output | Tokens/s | Quality | Acceptance |",
                  "|---|---|---:|---:|---:|---|---|"])
    for row in report["jobs"]:
        acceptance = row["acceptance"]
        score = f"{acceptance['passed']}/{acceptance['total_tests']}" if acceptance else "N/A"
        lines.append(table_row(
            row["job_id"], row["status"], row["input_tokens"], row["generated_tokens"],
            row["generation_speed"], row["quality_status"] or row["skip_reason"], score,
        ))
    lines.extend(["", "## Self-repair evidence", "",
                  "| Job | Baseline | Repair | Gained | Regressed | Status |",
                  "|---|---:|---:|---:|---:|---|"])
    for row in report["self_repairs"]:
        c = row["comparison"]
        lines.append(table_row(
            row["job_id"], f"{row['baseline_passed']}/{row['total_tests']}",
            f"{c['repair_passed']}/{c['total_tests']}" if c else None,
            len(c["gained_tests"]) if c else None,
            len(c["regressed_tests"]) if c else None, row["quality_status"],
        ))
    for row in report["self_repairs"]:
        c = row["comparison"]
        if c:
            lines.extend(["", f"### {row['job_id']}", "",
                          "- Gained: " + (", ".join(c["gained_tests"]) or "None"),
                          "- Regressed: " + (", ".join(c["regressed_tests"]) or "None"),
                          "- Remaining: " + (", ".join(c["remaining_failures"]) or "None")])
    lines.extend(["", "## Limitations", "",
                  "- Completed generation does not establish answer correctness.",
                  "- Missing metrics and acceptance receipts remain unassessed.",
                  "- Pending conditional jobs do not count as executed or skipped.",
                  "- Simulations are not model performance measurements.",
                  "- Self-repair evidence is separate from original benchmark jobs.",
                  "- Report generation performs no inference or candidate execution."])
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--dataset-kind", choices=("live", "simulation", "unspecified"),
                        default="unspecified")
    parser.add_argument("--acceptance", type=Path, action="append", default=[])
    parser.add_argument("--repair", type=Path, nargs="+", action="append", default=[],
                        help="Repair checkpoint followed by optional acceptance JSON.")
    args = parser.parse_args()
    if any(len(pair) not in (1, 2) for pair in args.repair):
        parser.error("--repair requires a checkpoint and optional receipt.")
    if args.output.exists():
        parser.error("Output directory already exists.")

    def load(path):
        return json.loads(path.read_text(encoding="utf-8"))

    root = Path(__file__).resolve().parents[1]
    report = build_profile_report(
        root, load(root / "workbench/evaluation_catalog.json"), args.checkpoint,
        acceptance=[load(path) for path in args.acceptance],
        repairs=[(pair[0], load(pair[1]) if len(pair) == 2 else None)
                 for pair in args.repair],
        dataset_kind=args.dataset_kind,
    )
    encoded = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False)
    markdown = render_markdown(report)
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "profile-report.json").write_text(encoded + "\n", encoding="utf-8")
    (args.output / "profile-report.md").write_text(markdown, encoding="utf-8")
    print(markdown)
    print("Output:", args.output)


if __name__ == "__main__":
    main()
