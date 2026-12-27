"""Combine functional acceptance and mutation-based quality evidence."""

import json

from workbench.repository_external import sha256
from workbench.repository_quality import evaluate_mutation_quality


def require(condition, message):
    if not condition:
        raise ValueError(message)


def test_groups_sha256(original_tests, additional_tests):
    canonical = json.dumps(
        {
            "original": sorted(set(original_tests)),
            "additional": sorted(set(additional_tests)),
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")

    return sha256(canonical)


def evaluate_repository_workflow(
    *,
    acceptance,
    original_tests,
    additional_tests,
    expected_mutation_ids,
    evidence_manifest=None,
    mutation_records=None,
):
    """Evaluate an accepted candidate without authorizing a merge."""

    original = set(original_tests)
    additional = set(additional_tests)
    expected = set(expected_mutation_ids)

    require(original and additional, "Test groups required.")

    require(
        not original.intersection(additional),
        "Original and additional test groups overlap.",
    )

    require(
        type(acceptance["accepted"]) is bool,
        "Invalid functional acceptance status.",
    )

    decision = {
        "repository": acceptance["repository"],
        "revision": acceptance["revision"],
        "candidate_sha256": acceptance["candidate_sha256"],
        "functional_acceptance_passed": False,
        "quality_evidence_complete": False,
        "quality_gate": None,
        "manual_quality_review_required": True,
        "automatic_merge_authorized": False,
        "production_deployment_authorized": False,
        "automated_cloud_requests": 0,
    }

    if not acceptance["accepted"]:
        decision["status"] = "functional_acceptance_failed"
        decision["recommended_action"] = "repair_candidate"
        return decision

    require(
        acceptance["status"] == "functional_acceptance_passed"
        and acceptance["manual_approval_verified"] is True
        and acceptance["snapshot_integrity_verified"] is True
        and acceptance["source_checkout_unchanged"] is True
        and acceptance["worktree_unchanged"] is True
        and acceptance["exact_success_identities"] is True
        and acceptance["automatic_merge_authorized"] is False
        and acceptance["original_tests_passed"] == len(original)
        and acceptance["additional_tests_passed"] == len(additional)
        and acceptance["total_tests_passed"]
        == len(original) + len(additional),
        "Inconsistent functional acceptance evidence.",
    )

    decision["functional_acceptance_passed"] = True

    if evidence_manifest is None and mutation_records is None:
        decision["status"] = "awaiting_quality_evidence"
        decision["recommended_action"] = "collect_quality_evidence"
        return decision

    require(
        evidence_manifest is not None
        and isinstance(mutation_records, bytes),
        "Incomplete mutation evidence input.",
    )

    require(expected, "Expected mutation identities required.")

    for key in ("repository", "revision", "candidate_sha256"):
        require(
            evidence_manifest[key] == acceptance[key],
            f"Mutation evidence identity mismatch: {key}",
        )

    require(
        evidence_manifest["records_sha256"] == sha256(mutation_records),
        "Mutation records integrity mismatch.",
    )

    require(
        evidence_manifest["test_groups_sha256"]
        == test_groups_sha256(original, additional),
        "Mutation test group identity mismatch.",
    )

    require(
        set(evidence_manifest["expected_mutation_ids"]) == expected,
        "Mutation plan identity mismatch.",
    )

    records = json.loads(mutation_records.decode("utf-8"))

    require(
        isinstance(records, list),
        "Mutation records must contain a list.",
    )

    quality = evaluate_mutation_quality(
        records,
        expected_mutation_ids=expected,
        original_tests=original,
        additional_tests=additional,
    )

    decision["quality_gate"] = quality
    decision["quality_evidence_complete"] = quality["evidence_complete"]
    decision["mutation_records_sha256"] = sha256(mutation_records)

    if not quality["evidence_complete"]:
        decision["status"] = "awaiting_quality_evidence"
        decision["recommended_action"] = "collect_quality_evidence"

    elif quality["status"] == "no_demonstrated_incremental_value":
        decision["status"] = "retain_as_benchmark"
        decision["recommended_action"] = "retain_without_merging"

    elif quality["status"] == "incremental_value_detected":
        decision["status"] = "manual_quality_review_required"
        decision["recommended_action"] = "review_candidate"

    else:
        raise ValueError("Unexpected quality gate decision.")

    return decision
