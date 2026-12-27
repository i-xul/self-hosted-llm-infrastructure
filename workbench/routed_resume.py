"""Resume a routed repair without repeating completed generations."""

import json
from pathlib import Path

from workbench.bundle_parser import recover_bundle

from workbench.routed_loop import (
    generate_local,
    manifest_sha256,
    run_routed_repair,
    sha256,
    source_hashes,
)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def cached_generator(previous_dir, generate=generate_local):
    """Reuse recorded responses when their model and prompt match."""

    previous = Path(previous_dir)
    summary = load(previous / "summary.json")
    attempts = summary["attempts"]
    position = 0

    def replay(model, prompt):
        nonlocal position

        if position >= len(attempts):
            return generate(model, prompt)

        attempt = attempts[position]
        directory = previous / f"attempt-{position + 1}"

        if (
            attempt["attempt"] != position + 1
            or attempt["model"] != model
        ):
            raise RuntimeError("Cached model identity mismatch.")

        if (
            (directory / "prompt.txt").read_bytes()
            != prompt.encode("utf-8")
        ):
            raise RuntimeError("Cached prompt identity mismatch.")

        evaluation = attempt["evaluation"]

        if load(directory / "result.json") != evaluation:
            raise RuntimeError("Cached result identity mismatch.")

        response = load(directory / "response.json")

        manifest = evaluation.get("candidate_manifest_sha256")

        if manifest is not None:
            sources, _ = recover_bundle(response["response"])
            hashes = source_hashes(sources)

            if (
                hashes != evaluation["source_sha256"]
                or manifest_sha256(hashes) != manifest
            ):
                raise RuntimeError("Cached candidate identity mismatch.")

            for name, content in sources.items():
                path = directory / "candidate-files" / name

                if path.read_bytes() != content:
                    raise RuntimeError("Cached source integrity mismatch.")

        position += 1

        return response

    return replay


def resume_routed_repair(
    *,
    previous_dir,
    approved_manifests,
    generate=generate_local,
    **kwargs,
):
    """Resume a review-paused workflow using explicitly approved hashes."""

    previous = Path(previous_dir)
    summary = load(previous / "summary.json")
    approved = frozenset(approved_manifests)

    if summary["stop_reason"] != "review_required":
        raise ValueError("Previous run is not waiting for review.")

    if (
        summary["baseline_manifest_sha256"]
        != manifest_sha256(source_hashes(kwargs["sources"]))
        or summary["acceptance_tests_sha256"]
        != sha256(kwargs["acceptance_tests"])
    ):
        raise ValueError("Resume baseline or test identity mismatch.")

    if summary.get("chain_repairs", False) != kwargs.get("chain_repairs", False):
        raise ValueError("Resume chaining mode mismatch.")

    attempts = summary["attempts"]
    pending = attempts[-1]["evaluation"]

    if (
        pending["status"] != "review_required"
        or not pending.get("candidate_manifest_sha256")
        or pending["candidate_manifest_sha256"] not in approved
    ):
        raise ValueError("Pending candidate is not explicitly approved.")

    for attempt in attempts:
        evaluation = attempt["evaluation"]

        if evaluation.get("candidate_executed"):
            if evaluation["candidate_manifest_sha256"] not in approved:
                raise ValueError("Previously executed candidate not approved.")

    models = list(kwargs["models"])

    if models[:len(attempts)] != [
        attempt["model"] for attempt in attempts
    ]:
        raise ValueError("Resume model order mismatch.")

    kwargs["models"] = models

    return run_routed_repair(
        approved_manifests=approved,
        generate=cached_generator(previous, generate),
        **kwargs,
    )
