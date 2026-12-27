"""Prepare a local-first coding task for explicitly authorized escalation."""

from workbench.routed_loop import (
    build_repair_prompt,
    manifest_sha256,
    sha256,
    source_hashes,
    test_statuses,
)


def build_escalation_package(
    *,
    summary,
    task,
    sources,
    evaluation,
    acceptance_tests,
    expected_tests,
):
    """Package the best verified candidate without contacting cloud services."""

    if (
        summary["accepted"] is not False
        or summary["escalation_required"] is not True
        or summary["stop_reason"] not in {
            "models_exhausted",
            "attempt_limit",
        }
    ):
        raise ValueError("Workflow is not eligible for escalation.")

    hashes = source_hashes(sources)
    manifest = manifest_sha256(hashes)
    tests_hash = sha256(acceptance_tests)

    if (
        evaluation["candidate_manifest_sha256"] != manifest
        or evaluation["source_sha256"] != hashes
        or evaluation["acceptance_tests_sha256"] != tests_hash
        or summary["acceptance_tests_sha256"] != tests_hash
    ):
        raise ValueError("Escalation source integrity mismatch.")

    statuses = test_statuses(evaluation, tuple(expected_tests))

    if (
        evaluation["accepted"] is not False
        or evaluation["passed"] != summary["best_passed"]
    ):
        raise ValueError("Unexpected best candidate result.")

    best_attempt = summary["best_attempt"]

    if best_attempt is not None:
        matching = [
            attempt
            for attempt in summary["attempts"]
            if attempt["attempt"] == best_attempt
        ]

        if len(matching) != 1:
            raise ValueError("Best attempt not found.")

        selected = matching[0]

        if (
            selected["evaluation"]["candidate_manifest_sha256"]
            != manifest
            or selected["evaluation"].get("candidate_executed")
            is not True
            or selected["model"] != summary["best_model"]
        ):
            raise ValueError("Best attempt identity mismatch.")

    elif summary["baseline_manifest_sha256"] != manifest:
        raise ValueError("Original baseline identity mismatch.")

    prompt = build_repair_prompt(
        task,
        sources,
        evaluation,
    )

    return {
        "schema_version": 1,
        "status": "awaiting_manual_escalation",
        "cloud_submission_authorized": False,
        "best_model": summary["best_model"],
        "best_passed": evaluation["passed"],
        "total_tests": evaluation["total_tests"],
        "candidate_manifest_sha256": manifest,
        "source_sha256": hashes,
        "acceptance_tests_sha256": tests_hash,
        "passing_tests": [
            name for name, status in statuses.items()
            if status == "ok"
        ],
        "remaining_failed_tests": [
            name for name, status in statuses.items()
            if status != "ok"
        ],
        "sources": {
            name: content.decode("utf-8")
            for name, content in sources.items()
        },
        "prompt": prompt,
        "prompt_sha256": sha256(prompt.encode("utf-8")),
    }
