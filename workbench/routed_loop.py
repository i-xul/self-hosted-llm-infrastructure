"""Local multi-model coding workflow with an explicit review gate."""

import hashlib
import json
import urllib.request
from pathlib import Path

from workbench.bundle_parser import REQUIRED_FILES, recover_bundle
from workbench.model_router import route_models
from workbench.multifile_runner import MultiFileDockerRunner


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def source_hashes(sources):
    if set(sources) != set(REQUIRED_FILES):
        raise ValueError("Unexpected source files.")

    return {
        name: sha256(source)
        for name, source in sources.items()
    }


def manifest_sha256(hashes):
    return sha256(
        json.dumps(
            hashes,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")
    )


def save_json(path, data):
    temporary = path.with_name(path.name + ".tmp")

    temporary.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    temporary.replace(path)


def test_statuses(result, expected_tests):
    items = result["test_results"]

    if (
        len(items) != len(expected_tests)
        or {item["test"] for item in items} != set(expected_tests)
    ):
        raise RuntimeError("Unexpected acceptance test selection.")

    statuses = {
        item["test"]: item["status"]
        for item in items
    }

    if set(statuses.values()) - {"FAIL", "ERROR", "ok"}:
        raise RuntimeError("Unexpected test status.")

    passed = sum(status == "ok" for status in statuses.values())

    if (
        result["passed"] != passed
        or result["total_tests"] != len(expected_tests)
        or result["accepted"] is not (passed == len(expected_tests))
    ):
        raise RuntimeError("Acceptance result mismatch.")

    return statuses


def build_repair_prompt(task, sources, evaluation):
    blocks = "\n\n".join(
        f"<<<FILE:{name}>>>\n"
        + sources[name].decode("utf-8").rstrip()
        + "\n<<<END FILE>>>"
        for name in REQUIRED_FILES
    )

    return (
        "You are a Python software developer.\n"
        "Repair the implementation without breaking passing behavior.\n"
        "Do not modify or bypass acceptance tests.\n\n"
        "REQUIREMENTS:\n"
        + task
        + "\n\nCURRENT IMPLEMENTATION:\n"
        + blocks
        + "\n\nACCEPTANCE TEST FEEDBACK:\n"
        + evaluation["output"][-6000:]
        + "\n\nReturn exactly two complete source blocks:\n"
        "<<<FILE:policy.py>>>\n"
        "Python source\n"
        "<<<END FILE>>>\n"
        "<<<FILE:health_report.py>>>\n"
        "Python source\n"
        "<<<END FILE>>>\n"
        "No Markdown fences or external explanations."
    )


def generate_local(model, prompt, *, num_ctx=4096, num_predict=2048):
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "keep_alive": 0,
        "options": {
            "temperature": 0,
            "seed": 42,
            "num_ctx": num_ctx,
            "num_predict": num_predict,
        },
    }

    if model == "qwen3:8b":
        payload["think"] = False

    request = urllib.request.Request(
        "http://127.0.0.1:11434/api/generate",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    with urllib.request.urlopen(request, timeout=600) as response:
        raw = response.read(1048577)

    if len(raw) > 1048576:
        raise ValueError("Model response exceeds size limit.")

    return json.loads(raw)


def run_routed_repair(
    *,
    task,
    sources,
    baseline,
    acceptance_tests,
    expected_tests,
    models,
    approved_manifests,
    output_dir,
    max_attempts=3,
    chain_repairs=False,
    generate=generate_local,
    runner=None,
):
    """Route repair attempts through local models and Docker."""

    hashes = source_hashes(sources)
    manifest = manifest_sha256(hashes)
    tests_hash = sha256(acceptance_tests)

    if (
        baseline["candidate_manifest_sha256"] != manifest
        or baseline["source_sha256"] != hashes
        or baseline["acceptance_tests_sha256"] != tests_hash
    ):
        raise ValueError("Baseline integrity mismatch.")

    expected_tests = tuple(expected_tests)
    before = test_statuses(baseline, expected_tests)

    approved = frozenset(approved_manifests)

    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=False)

    if runner is None:
        runner = MultiFileDockerRunner()

    attempts = 0

    current_sources = sources
    current_evaluation = baseline
    current_statuses = before

    def evaluate_model(model):
        nonlocal attempts, current_sources
        nonlocal current_evaluation, current_statuses

        prompt = build_repair_prompt(
            task, current_sources, current_evaluation
        )
        input_manifest = manifest_sha256(
            source_hashes(current_sources)
        )

        attempts += 1
        directory = output / f"attempt-{attempts}"
        directory.mkdir()

        (directory / "prompt.txt").write_text(
            prompt,
            encoding="utf-8",
            newline="\n",
        )

        def finish(status, **extra):
            result = {
                "model": model,
                "repair_input_manifest_sha256": input_manifest,
                "repair_input_passed": current_evaluation["passed"],
                "status": status,
                "repaired_passed": None,
                "accepted": None,
                "regressed_tests": [],
            }

            result.update(extra)
            save_json(directory / "result.json", result)

            return result

        try:
            response = generate(model, prompt)

        except (OSError, RuntimeError, ValueError) as error:
            return finish("evaluation_error", error=str(error))

        save_json(directory / "response.json", response)

        try:
            if (
                not isinstance(response, dict)
                or response.get("done") is not True
                or response.get("done_reason") != "stop"
            ):
                raise ValueError("Incomplete model response.")

            candidate, recovery = recover_bundle(
                response.get("response")
            )

        except (ValueError, SyntaxError, UnicodeError) as error:
            return finish("invalid_candidate", error=str(error))

        candidate_hashes = source_hashes(candidate)
        candidate_manifest = manifest_sha256(candidate_hashes)

        candidate_dir = directory / "candidate-files"
        candidate_dir.mkdir()

        for name, content in candidate.items():
            (candidate_dir / name).write_bytes(content)

        metadata = {
            "candidate_manifest_sha256": candidate_manifest,
            "source_sha256": candidate_hashes,
            "recovery_method": recovery,
            "generated_tokens": response.get("eval_count", 0),
            "candidate_executed": False,
        }

        if candidate_manifest not in approved:
            return finish("review_required", **metadata)

        try:
            result = runner.run_reviewed_files(
                sources=candidate,
                acceptance_tests=acceptance_tests,
                reviewed_sha256=candidate_hashes,
                required_files=REQUIRED_FILES,
                expected_tests=expected_tests,
            )

            if (
                result["candidate_manifest_sha256"]
                != candidate_manifest
                or result["source_sha256"] != candidate_hashes
                or result["acceptance_tests_sha256"] != tests_hash
            ):
                raise RuntimeError("Evaluation integrity mismatch.")

            after = test_statuses(result, expected_tests)

        except (OSError, RuntimeError, ValueError) as error:
            return finish(
                "evaluation_error",
                error=str(error),
                **metadata,
            )

        save_json(directory / "evaluation.json", result)

        metadata["candidate_executed"] = True

        regressions = [
            name for name in expected_tests
            if current_statuses[name] == "ok" and after[name] != "ok"
        ]

        promote = (
            chain_repairs
            and not regressions
            and result["passed"] > current_evaluation["passed"]
        )
        metadata["promoted_to_next_repair"] = promote

        outcome = finish(
            "accepted" if result["accepted"] else "rejected",
            repaired_passed=result["passed"],
            accepted=result["accepted"],
            regressed_tests=regressions,
            **metadata,
        )

        if promote:
            current_sources = candidate
            current_evaluation = result
            current_statuses = after

        return outcome

    summary = route_models(
        models=models,
        evaluate=evaluate_model,
        baseline_passed=baseline["passed"],
        total_tests=len(expected_tests),
        max_attempts=max_attempts,
    )

    summary["chain_repairs"] = chain_repairs
    summary["baseline_manifest_sha256"] = manifest
    summary["acceptance_tests_sha256"] = tests_hash

    save_json(output / "summary.json", summary)

    return summary
