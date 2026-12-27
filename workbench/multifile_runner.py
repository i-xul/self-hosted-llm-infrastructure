"""Restricted Docker execution for reviewed multi-file candidates."""

from __future__ import annotations

import hashlib
import json
import re
import sys

from workbench.docker_runner import (
    DockerRunner,
    EXECUTION_SCRIPT,
    MAX_SOURCE_BYTES,
    parse_acceptance_result,
)


MAX_MODULES = 8

MULTIFILE_EXECUTION_SCRIPT = """
import json
import re
import subprocess
import sys
from pathlib import Path

payload = json.load(sys.stdin)

sources = payload["candidate"]

if not isinstance(sources, dict) or not 1 <= len(sources) <= 8:
    raise ValueError("Invalid source collection.")

workspace = Path("/tmp/workspace")
workspace.mkdir(exist_ok=False)

for name, content in sources.items():
    if not re.fullmatch(r"[a-z][a-z0-9_]*[.]py", name):
        raise ValueError("Invalid module filename.")

    if name.startswith("test_") or name[:-3] in sys.stdlib_module_names:
        raise ValueError("Reserved module filename.")

    (workspace / name).write_bytes(content.encode("utf-8"))

(workspace / "test_acceptance.py").write_bytes(
    payload["acceptance_tests"].encode("utf-8")
)

result = subprocess.run(
    [
        sys.executable,
        "-I",
        "-B",
        "-m",
        "unittest",
        "discover",
        "-s",
        str(workspace),
        "-p",
        "test_acceptance.py",
        "-v",
    ],
    cwd=workspace,
    check=False,
)

sys.exit(result.returncode)
"""


def validate_sources(
    sources,
    reviewed_sha256,
    required_files,
):
    """Validate the exact reviewed module selection."""

    required = tuple(required_files)

    if (
        not isinstance(sources, dict)
        or not isinstance(reviewed_sha256, dict)
        or not 1 <= len(required) <= MAX_MODULES
        or len(set(required)) != len(required)
        or set(sources) != set(required)
        or set(reviewed_sha256) != set(required)
    ):
        raise ValueError("Unexpected module selection.")

    decoded = {}
    hashes = {}
    total_bytes = 0

    for name in sorted(required):
        if not isinstance(name, str) or not re.fullmatch(
            r"[a-z][a-z0-9_]*[.]py",
            name,
        ):
            raise ValueError("Invalid module filename.")

        if name.startswith("test_") or name[:-3] in sys.stdlib_module_names:
            raise ValueError("Reserved module filename.")

        source = sources[name]

        if not isinstance(source, bytes) or not source:
            raise ValueError(f"Invalid source: {name}")

        if len(source) > MAX_SOURCE_BYTES:
            raise ValueError(f"Module too large: {name}")

        total_bytes += len(source)

        digest = hashlib.sha256(source).hexdigest()

        if digest != reviewed_sha256[name]:
            raise ValueError(f"Reviewed source hash mismatch: {name}")

        decoded[name] = source.decode("utf-8")
        hashes[name] = digest

    if total_bytes > MAX_SOURCE_BYTES:
        raise ValueError("Combined source size exceeds limit.")

    return decoded, hashes


def manifest_sha256(hashes):
    """Hash the canonical filename-to-SHA256 manifest."""

    encoded = json.dumps(
        hashes,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")

    return hashlib.sha256(encoded).hexdigest()


class MultiFileDockerRunner(DockerRunner):
    """Reuse the existing Docker sandbox for multiple Python modules."""

    def build_command(self, name):
        command = super().build_command(name)

        if command[-1] != EXECUTION_SCRIPT:
            raise RuntimeError("Unexpected base runner command structure.")

        command[-1] = MULTIFILE_EXECUTION_SCRIPT

        return command

    def run_reviewed(self, **kwargs):
        raise TypeError("Use run_reviewed_files for multi-file execution.")

    def run_reviewed_files(
        self,
        *,
        sources,
        acceptance_tests,
        reviewed_sha256,
        required_files,
        expected_tests,
    ):
        decoded, hashes = validate_sources(
            sources,
            reviewed_sha256,
            required_files,
        )

        if (
            not isinstance(acceptance_tests, bytes)
            or not acceptance_tests
            or len(acceptance_tests) > MAX_SOURCE_BYTES
        ):
            raise ValueError("Invalid acceptance test source.")

        expected_tests = tuple(expected_tests)

        if (
            not expected_tests
            or len(set(expected_tests)) != len(expected_tests)
            or any(
                not isinstance(name, str)
                or not re.fullmatch(r"test_[a-zA-Z0-9_]+", name)
                for name in expected_tests
            )
        ):
            raise ValueError("Invalid expected test names.")

        acceptance_text = acceptance_tests.decode("utf-8")
        digest = manifest_sha256(hashes)

        self.verify_image()

        result = self._execute(
            decoded,
            acceptance_text,
        )

        record = parse_acceptance_result(
            output=result.stdout + result.stderr,
            exit_code=result.returncode,
            expected_tests=expected_tests,
            candidate_sha256=digest,
        )

        record["candidate_type"] = "multi_file"
        record["candidate_manifest_sha256"] = digest
        record["source_sha256"] = hashes
        record["source_files"] = sorted(hashes)
        record["source_file_count"] = len(hashes)
        record["acceptance_tests_sha256"] = hashlib.sha256(
            acceptance_tests
        ).hexdigest()

        return record
