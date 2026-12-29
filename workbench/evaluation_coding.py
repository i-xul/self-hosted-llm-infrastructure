"""Reviewed single-file coding benchmarks for unified evaluation."""

import argparse
import ast
import hashlib
import json

from pathlib import Path

from workbench.coding_loop import initial_prompt, extract_candidate
from workbench.docker_runner import DockerRunner
from workbench.evaluation_catalog import (
    build_plan,
    verify_catalog,
    fingerprint,
)
from workbench.evaluation_report import read_checkpoint
from workbench.evaluation_multifile import (
    CASE_ID,
    build_multifile_prompt,
    multifile_candidate_metadata,
    evaluate_multifile,
)


SUPPORTED_CASES = {
    "coding:service-config-validation",
    "coding:service-health-summary",
    CASE_ID,
}


def supports_coding_case(case_id):
    return case_id in SUPPORTED_CASES


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def read_fixture(root, case, filename):
    root = Path(root).resolve()

    matches = [
        item for item in case["files"]
        if Path(item["path"]).name == filename
    ]

    if len(matches) != 1:
        raise ValueError(f"Unexpected fixture selection: {filename}")

    expected = matches[0]
    path = (root / expected["path"]).resolve()

    if fingerprint(root, path) != expected:
        raise RuntimeError(f"Fixture changed: {filename}")

    return path.read_bytes().replace(b"\r\n", b"\n")


def build_coding_prompt(root, case):
    if not supports_coding_case(case["id"]):
        raise ValueError("Unsupported coding case.")

    task = read_fixture(root, case, "task.md").decode("utf-8")
    if case["id"] == CASE_ID:
        return build_multifile_prompt(root, case, task)

    starter = read_fixture(root, case, "starter.py").decode("utf-8")

    return initial_prompt(task, starter)


def coding_candidate_metadata(response, case_id=None):
    try:
        if case_id == CASE_ID:
            return {
                "quality_status": "review_required",
                "candidate_executed": False,
                "candidate_error": None,
                **multifile_candidate_metadata(response),
            }

        candidate = extract_candidate(response)

    except (ValueError, SyntaxError, TypeError) as error:
        return {
            "quality_status": "invalid_candidate",
            "candidate_sha256": None,
            "candidate_executed": False,
            "candidate_error": str(error),
        }

    return {
        "quality_status": "review_required",
        "candidate_sha256": sha256(candidate),
        "candidate_executed": False,
        "candidate_error": None,
    }


def expected_test_names(source):
    tree = ast.parse(source.decode("utf-8"))

    names = tuple(
        method.name
        for node in tree.body
        if isinstance(node, ast.ClassDef)
        for method in node.body
        if isinstance(method, ast.FunctionDef)
        and method.name.startswith("test_")
    )

    if not names or len(names) != len(set(names)):
        raise ValueError("Invalid acceptance test manifest.")

    return names


def reviewed_candidate(
    root,
    catalog,
    checkpoint,
    job_id,
    approved_sha256,
    *,
    runner=None,
):
    """Verify stored candidate and human approval before Docker execution."""

    root = Path(root).resolve()
    verify_catalog(root, catalog)

    plan, plan_digest, records = read_checkpoint(checkpoint)

    expected_plan = build_plan(
        root,
        catalog,
        plan["model"],
        plan["profile"],
    )

    if any(plan.get(key) != value for key, value in expected_plan.items()):
        raise RuntimeError("Checkpoint catalog or plan mismatch.")

    matches = [
        record for record in records
        if record["job_id"] == job_id
    ]

    if len(matches) != 1:
        raise ValueError("Unknown evaluation job.")

    record = matches[0]
    job = record["job"]
    result = record["result"] or {}

    if (
        record["status"] != "completed"
        or job["kind"] != "coding"
        or not supports_coding_case(job["case_id"])
        or result.get("quality_status") != "review_required"
        or result.get("candidate_executed") is not False
        or result.get("job") != job
        or result.get("model") != plan["model"]
        or result.get("model_identity") != plan.get("model_identity")
    ):
        raise RuntimeError("Job is not a reviewable coding candidate.")

    if job["case_id"] == CASE_ID:
        metadata = multifile_candidate_metadata(result["response"])
        actual_sha256 = metadata["candidate_sha256"]

        if metadata["source_sha256"] != result.get("source_sha256"):
            raise ValueError("Stored source manifest mismatch.")

    else:
        candidate = extract_candidate(result["response"])
        actual_sha256 = sha256(candidate)

    if (
        actual_sha256 != result["candidate_sha256"]
        or actual_sha256 != approved_sha256
    ):
        raise ValueError("Candidate approval hash mismatch.")

    case = next(
        item for item in catalog["cases"]
        if item["id"] == job["case_id"]
    )

    acceptance = read_fixture(root, case, "test_acceptance.py")
    expected = expected_test_names(acceptance)

    if job["case_id"] == CASE_ID:
        evaluation = evaluate_multifile(
            result["response"],
            result["source_sha256"],
            approved_sha256,
            acceptance,
            expected,
            runner=runner,
        )

    else:
        runner = runner if runner is not None else DockerRunner()

        evaluation = runner.run_reviewed(
            candidate=candidate,
            acceptance_tests=acceptance,
            reviewed_sha256=approved_sha256,
            expected_tests=expected,
        )

    return {
        "schema_version": 1,
        "checkpoint_plan_sha256": plan_digest,
        "job_id": job_id,
        "model": plan["model"],
        "model_identity": plan["model_identity"],
        "candidate_sha256": actual_sha256,
        "acceptance_tests_sha256": sha256(acceptance),
        "candidate_executed": True,
        "evaluation": evaluation,
        "quality_status": (
            "accepted" if evaluation["accepted"] else "not_accepted"
        ),
        "cloud_api_requests": 0,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Execute a reviewed coding benchmark candidate."
    )

    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--approved-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)

    args = parser.parse_args()

    if args.output.exists():
        raise FileExistsError(args.output)

    root = Path(__file__).resolve().parents[1]

    catalog = json.loads(
        (root / "workbench/evaluation_catalog.json")
        .read_text(encoding="utf-8")
    )

    report = reviewed_candidate(
        root,
        catalog,
        args.checkpoint,
        args.job_id,
        args.approved_sha256,
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)

    with args.output.open("x", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)

    print(json.dumps(report, indent=2, ensure_ascii=False))

    return 0 if report["evaluation"]["accepted"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
