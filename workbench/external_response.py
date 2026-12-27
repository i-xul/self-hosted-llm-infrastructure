"""Receive and validate external model responses without automatic execution."""

from workbench.bundle_parser import recover_bundle
from workbench.multifile_runner import MultiFileDockerRunner
from workbench.routed_loop import (
    manifest_sha256,
    sha256,
    source_hashes,
    test_statuses,
)


def prepare_response(package, response_text, acceptance_tests):
    """Parse an external response and prepare it for manual review."""

    if package["status"] != "awaiting_manual_escalation":
        raise ValueError("Invalid escalation state.")

    original = {
        name: content.encode("utf-8")
        for name, content in package["sources"].items()
    }

    original_hashes = source_hashes(original)

    if (
        original_hashes != package["source_sha256"]
        or manifest_sha256(original_hashes)
        != package["candidate_manifest_sha256"]
        or sha256(package["prompt"].encode("utf-8"))
        != package["prompt_sha256"]
    ):
        raise ValueError("Escalation package integrity mismatch.")

    if sha256(acceptance_tests) != package["acceptance_tests_sha256"]:
        raise ValueError("Acceptance tests changed.")

    passing = package["passing_tests"]
    failing = package["remaining_failed_tests"]
    names = passing + failing

    if (
        not failing
        or len(passing) != package["best_passed"]
        or len(names) != package["total_tests"]
        or len(set(names)) != len(names)
    ):
        raise ValueError("Invalid escalation test metadata.")

    sources, recovery = recover_bundle(response_text)
    hashes = source_hashes(sources)
    manifest = manifest_sha256(hashes)

    return sources, {
        "status": "review_required",
        "candidate_executed": False,
        "candidate_manifest_sha256": manifest,
        "source_sha256": hashes,
        "response_sha256": sha256(response_text.encode("utf-8")),
        "original_manifest_sha256": package["candidate_manifest_sha256"],
        "candidate_changed": (
            manifest != package["candidate_manifest_sha256"]
        ),
        "recovery_method": recovery,
        "acceptance_tests_sha256": sha256(acceptance_tests),
    }


def evaluate_response(
    *,
    package,
    response_text,
    acceptance_tests,
    approved_manifest,
    runner=None,
):
    """Execute only an explicitly reviewed external candidate."""

    sources, review = prepare_response(
        package, response_text, acceptance_tests
    )

    if (
        not approved_manifest
        or approved_manifest != review["candidate_manifest_sha256"]
    ):
        raise ValueError("External candidate is not explicitly approved.")

    expected_tests = tuple(
        package["passing_tests"]
        + package["remaining_failed_tests"]
    )

    if runner is None:
        runner = MultiFileDockerRunner()

    result = runner.run_reviewed_files(
        sources=sources,
        acceptance_tests=acceptance_tests,
        reviewed_sha256=review["source_sha256"],
        required_files=tuple(sources),
        expected_tests=expected_tests,
    )

    if (
        result["candidate_manifest_sha256"] != approved_manifest
        or result["source_sha256"] != review["source_sha256"]
        or result["acceptance_tests_sha256"]
        != review["acceptance_tests_sha256"]
    ):
        raise RuntimeError("External evaluation identity mismatch.")

    statuses = test_statuses(result, expected_tests)

    regressions = [
        name for name in package["passing_tests"]
        if statuses[name] != "ok"
    ]

    accepted = result["accepted"] is True and not regressions

    return {
        **review,
        "status": "accepted" if accepted else "rejected",
        "candidate_executed": True,
        "accepted": accepted,
        "original_passed": package["best_passed"],
        "passed": result["passed"],
        "total_tests": result["total_tests"],
        "score_change": result["passed"] - package["best_passed"],
        "regressed_tests": regressions,
        "evaluation": result,
    }
