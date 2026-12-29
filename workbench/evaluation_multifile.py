"""Multi-file coding evaluation adapter."""

import hashlib

from pathlib import Path

from workbench.bundle_parser import REQUIRED_FILES, recover_bundle
from workbench.evaluation_catalog import fingerprint
from workbench.multifile_runner import (
    MultiFileDockerRunner,
    manifest_sha256,
)


CASE_ID = "coding:service-health-report"


def read_bundle(root, case, directory):
    root = Path(root).resolve()

    if directory not in {"starter", "reference"}:
        raise ValueError("Invalid bundle fixture directory.")

    if case["id"] != CASE_ID:
        raise ValueError("Invalid multi-file case.")

    sources = {}

    for name in REQUIRED_FILES:
        relative = f"workbench/tasks/service-health-report/{directory}/{name}"

        matches = [
            item for item in case["files"]
            if item["path"] == relative
        ]

        if len(matches) != 1:
            raise RuntimeError(f"Missing fixture: {relative}")

        path = (root / relative).resolve()

        if fingerprint(root, path) != matches[0]:
            raise RuntimeError(f"Fixture changed: {relative}")

        sources[name] = path.read_bytes().replace(b"\r\n", b"\n")

    return sources


def format_bundle(sources):
    if set(sources) != set(REQUIRED_FILES):
        raise ValueError("Unexpected bundle filenames.")

    return "\n".join(
        f"<<<FILE:{name}>>>\n"
        + sources[name].decode("utf-8").rstrip()
        + "\n<<<END FILE>>>"
        for name in REQUIRED_FILES
    )


def build_multifile_prompt(root, case, task):
    starter = read_bundle(root, case, "starter")

    return (
        "You are a Python software developer.\n"
        "Repair both modules according to the requirements.\n"
        "Return only the two complete source blocks.\n"
        "Preserve the exact filenames and source block markers.\n"
        "Do not include Markdown or explanations.\n\n"
        "REQUIREMENTS:\n"
        + task
        + "\n\nSTARTER SOURCE BLOCKS:\n"
        + format_bundle(starter)
    )


def extract_multifile_candidate(response):
    if response.get("done") is not True:
        raise ValueError("Incomplete model response.")

    if response.get("done_reason") != "stop":
        raise ValueError("Unexpected generation termination.")

    sources, parsing = recover_bundle(response.get("response"))

    hashes = {
        name: hashlib.sha256(source).hexdigest()
        for name, source in sources.items()
    }

    return sources, hashes, manifest_sha256(hashes), parsing


def multifile_candidate_metadata(response):
    sources, hashes, digest, parsing = extract_multifile_candidate(
        response
    )

    return {
        "candidate_sha256": digest,
        "candidate_type": "multi_file",
        "source_sha256": hashes,
        "source_files": sorted(sources),
        "parsing": parsing,
    }


def evaluate_multifile(
    response,
    expected_hashes,
    approved_sha256,
    acceptance,
    expected_tests,
    *,
    runner=None,
):
    sources, hashes, manifest, _ = extract_multifile_candidate(
        response
    )

    if manifest != approved_sha256 or hashes != expected_hashes:
        raise ValueError("Reviewed multi-file manifest mismatch.")

    runner = runner if runner is not None else MultiFileDockerRunner()

    return runner.run_reviewed_files(
        sources=sources,
        acceptance_tests=acceptance,
        reviewed_sha256=hashes,
        required_files=REQUIRED_FILES,
        expected_tests=expected_tests,
    )
