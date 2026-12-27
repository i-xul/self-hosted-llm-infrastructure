"""Execute explicitly reviewed repository candidates in isolation."""

import json
import re
from pathlib import Path, PurePosixPath

from workbench.repository_external import sha256
from workbench.repository_context import inspect_repository
from workbench.repository_worktree import repository_status
from workbench.repository_test_runner import (
    DOCKER_IMAGE,
    stage_repository_snapshot,
    run_repository_tests,
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def save(path, data):
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def validate_approval(receipt, approved_sha256):
    source = receipt["source"]
    metadata = receipt["metadata"]

    require(isinstance(source, bytes), "Invalid candidate source.")

    require(
        metadata["status"] == "review_required"
        and metadata["candidate_executed"] is False
        and metadata["manual_approval_required"] is True
        and metadata["automatic_merge_authorized"] is False
        and metadata["protected_source_unchanged"] is True,
        "Candidate is not awaiting explicit review approval.",
    )

    require(
        isinstance(approved_sha256, str)
        and re.fullmatch(r"[a-f0-9]{64}", approved_sha256)
        is not None,
        "Explicit candidate SHA256 approval required.",
    )

    require(
        metadata["candidate_sha256"] == approved_sha256
        and sha256(source) == approved_sha256,
        "Approved candidate integrity mismatch.",
    )

    return source


def validate_candidate_path(path):
    require(
        isinstance(path, str)
        and re.fullmatch(
            r"tests/test_[A-Za-z0-9_]+\.py",
            path,
        ) is not None,
        "Only a new test module under tests/ is permitted.",
    )

    return PurePosixPath(path)


def successful_test_names(result):
    output = result["stdout"] + "\n" + result["stderr"]

    matches = re.findall(
        r"^(test_\S+ \([^)]+\))(?:\r?\n(?!test_\S+ \()[^\r\n]+)? \.\.\. ok[ \t]*\r?$",
        output,
        re.MULTILINE,
    )

    require(
        len(matches) == len(set(matches)),
        "Duplicate successful test identity.",
    )

    return set(matches)


def evaluate_acceptance(
    result,
    *,
    original_tests,
    additional_tests,
):
    original = set(original_tests)
    additional = set(additional_tests)

    require(original and additional, "Test groups required.")

    require(
        not original.intersection(additional),
        "Original and additional test groups overlap.",
    )

    expected = original | additional
    successful = successful_test_names(result)

    original_passed = successful.intersection(original)
    additional_passed = successful.intersection(additional)

    exact_success_identities = successful == expected

    accepted = bool(
        result["docker_image"] == DOCKER_IMAGE
        and result["exit_code"] == 0
        and result["passed"] is True
        and result["test_count"] == len(expected)
        and exact_success_identities
    )

    return {
        "accepted": accepted,
        "status": (
            "functional_acceptance_passed"
            if accepted
            else "functional_acceptance_failed"
        ),
        "original_tests_expected": len(original),
        "original_tests_passed": len(original_passed),
        "additional_tests_expected": len(additional),
        "additional_tests_passed": len(additional_passed),
        "total_tests_expected": len(expected),
        "total_tests_discovered": result["test_count"],
        "total_tests_passed": len(successful.intersection(expected)),
        "original_tests_not_confirmed": sorted(
            original - original_passed
        ),
        "additional_tests_not_confirmed": sorted(
            additional - additional_passed
        ),
        "unexpected_successful_tests": sorted(
            successful - expected
        ),
        "exact_success_identities": exact_success_identities,
        "docker_exit_code": result["exit_code"],
        "docker_image": result["docker_image"],
        "quality_review_required": True,
        "automatic_merge_authorized": False,
    }


def verify_snapshot(snapshot, hashes):
    actual = {
        file.relative_to(snapshot).as_posix()
        for file in snapshot.rglob("*")
        if file.is_file()
    }

    require(
        actual == set(hashes),
        "Unexpected snapshot files.",
    )

    for filename, digest in hashes.items():
        require(
            sha256((snapshot / filename).read_bytes()) == digest,
            f"Snapshot integrity mismatch: {filename}",
        )


def run_reviewed_candidate(
    *,
    receipt,
    approved_sha256,
    candidate_path,
    source_repository,
    worktree,
    baseline_manifest,
    baseline_result,
    expected_additional_tests,
    output_dir,
    timeout=180,
):
    """Run a reviewed test candidate without changing either checkout."""

    candidate = validate_approval(
        receipt,
        approved_sha256,
    )

    path = validate_candidate_path(candidate_path)
    metadata = receipt["metadata"]
    revision = metadata["revision"]

    source_repository = Path(source_repository).resolve()
    worktree = Path(worktree).resolve()
    output_dir = Path(output_dir).resolve()

    require(
        source_repository != worktree,
        "An independent worktree is required.",
    )

    for repository in (source_repository, worktree):
        require(
            not output_dir.is_relative_to(repository),
            "Output must remain outside repository checkouts.",
        )

        require(
            inspect_repository(repository)["revision"] == revision,
            "Repository revision mismatch.",
        )

    source_before = repository_status(source_repository)
    worktree_before = repository_status(worktree)

    require(not worktree_before, "Worktree is not clean.")

    original_tests = successful_test_names(baseline_result)
    additional_tests = set(expected_additional_tests)

    require(
        baseline_result["passed"] is True
        and baseline_result["exit_code"] == 0
        and baseline_result["docker_image"] == DOCKER_IMAGE
        and baseline_result["test_count"] == len(original_tests)
        and bool(original_tests),
        "Invalid original acceptance baseline.",
    )

    require(
        additional_tests
        and not original_tests.intersection(additional_tests),
        "Invalid additional test selection.",
    )

    require(
        baseline_manifest["revision"] == revision,
        "Baseline revision mismatch.",
    )

    require(
        path.as_posix() not in baseline_manifest["files"],
        "Candidate would overwrite an original file.",
    )

    output_dir.mkdir(exist_ok=False)

    snapshot = output_dir / "snapshot"

    manifest = stage_repository_snapshot(
        worktree,
        revision=revision,
        destination=snapshot,
    )

    require(
        manifest == baseline_manifest,
        "Original snapshot differs from baseline.",
    )

    with (snapshot / path.as_posix()).open("xb") as file:
        file.write(candidate)

    hashes = dict(manifest["files"])
    hashes[path.as_posix()] = approved_sha256

    verify_snapshot(snapshot, hashes)

    save(output_dir / "candidate-manifest.json", {
        "revision": revision,
        "candidate_sha256": approved_sha256,
        "files": hashes,
    })

    try:
        result = run_repository_tests(
            snapshot,
            timeout=timeout,
        )

        save(output_dir / "docker-result.json", result)

    finally:
        verify_snapshot(snapshot, hashes)

        require(
            repository_status(source_repository) == source_before,
            "Original source checkout changed.",
        )

        require(
            repository_status(worktree) == worktree_before,
            "Worktree changed.",
        )

        for repository in (source_repository, worktree):
            require(
                inspect_repository(repository)["revision"] == revision,
                "Repository revision changed.",
            )

    summary = evaluate_acceptance(
        result,
        original_tests=original_tests,
        additional_tests=additional_tests,
    )

    summary.update({
        "repository": metadata["repository"],
        "revision": revision,
        "provider": metadata["provider"],
        "candidate_sha256": approved_sha256,
        "parent_candidate_sha256": metadata["parent_candidate_sha256"],
        "candidate_path": path.as_posix(),
        "manual_approval_verified": True,
        "snapshot_integrity_verified": True,
        "source_checkout_unchanged": True,
        "worktree_unchanged": True,
        "automated_cloud_requests": 0,
        "production_deployments": 0,
    })

    save(output_dir / "acceptance-result.json", summary)

    return summary
