"""Restricted Docker execution for reviewed coding candidates."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import uuid

from dataclasses import dataclass

from workbench.process_limits import (
    OutputLimitExceeded,
    run_bounded,
)


DEFAULT_IMAGE_ID = (
    "sha256:8ecf205d1da0963036b80808e1d91b2a92"
    "c6eb305ecf9e663b5b4934e33d0f1f"
)

MAX_SOURCE_BYTES = 65536

EXECUTION_SCRIPT = """
import json
import subprocess
import sys
from pathlib import Path

payload = json.load(sys.stdin)

Path("/tmp/candidate.py").write_text(
    payload["candidate"],
    encoding="utf-8",
)

Path("/tmp/test_acceptance.py").write_text(
    payload["acceptance_tests"],
    encoding="utf-8",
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
        "/tmp",
        "-p",
        "test_acceptance.py",
        "-v",
    ],
    cwd="/tmp",
    check=False,
)

sys.exit(result.returncode)
"""


@dataclass(frozen=True)
class DockerRunner:
    """Execute explicitly reviewed candidates in restricted containers."""

    image_id: str = DEFAULT_IMAGE_ID
    timeout: int = 45

    def __post_init__(self):
        if not re.fullmatch(
            r"sha256:[0-9a-f]{64}",
            self.image_id,
        ):
            raise ValueError("A pinned Docker image ID is required.")

        if not 1 <= self.timeout <= 120:
            raise ValueError("Invalid execution timeout.")

    def build_command(self, name):
        return [
            "docker", "run",
            "--rm",
            "--interactive",
            "--name", name,
            "--pull", "never",
            "--log-driver", "none",
            "--network", "none",
            "--read-only",
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges:true",
            "--user", "65532:65532",
            "--memory", "256m",
            "--memory-swap", "256m",
            "--cpus", "1.0",
            "--pids-limit", "32",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,nodev,size=16m,mode=1777",
            "--workdir", "/tmp",
            "--env", "HOME=/tmp",
            self.image_id,
            "python", "-I", "-B", "-c",
            EXECUTION_SCRIPT,
        ]

    def verify_image(self):
        result = subprocess.run(
            ["docker", "image", "inspect", self.image_id],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
            check=True,
        )

        images = json.loads(result.stdout)

        if len(images) != 1:
            raise RuntimeError("Unexpected image metadata.")

        image = images[0]

        if image.get("Id") != self.image_id:
            raise RuntimeError("Docker image ID mismatch.")

        if image.get("Os") != "linux":
            raise RuntimeError("Linux image required.")

        if image.get("Config", {}).get("Volumes"):
            raise RuntimeError("Image declares unexpected volumes.")

        return image

    def _execute(self, candidate, acceptance_tests):
        name = "coding-workbench-" + uuid.uuid4().hex[:12]

        try:
            return run_bounded(
                self.build_command(name),
                input_text=json.dumps({
                    "candidate": candidate,
                    "acceptance_tests": acceptance_tests,
                }),
                timeout=self.timeout,
                max_output_bytes=65536,
            )

        except (
            subprocess.TimeoutExpired,
            OutputLimitExceeded,
            RuntimeError,
        ) as error:

            cleanup = subprocess.run(
                ["docker", "rm", "--force", name],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
                check=False,
            )

            if (
                cleanup.returncode != 0
                and "No such container" not in cleanup.stderr
            ):
                raise RuntimeError(
                    f"Container cleanup could not be verified: {name}"
                ) from error

            if isinstance(error, OutputLimitExceeded):
                raise RuntimeError(
                    f"Container output limit exceeded: {name}"
                ) from error

            if isinstance(error, subprocess.TimeoutExpired):
                raise RuntimeError(
                    f"Container execution timed out: {name}"
                ) from error

            raise RuntimeError(
                f"Container execution failed: {name}"
            ) from error

    def run_reviewed(
        self,
        *,
        candidate: bytes,
        acceptance_tests: bytes,
        reviewed_sha256: str,
        expected_tests: tuple[str, ...],
    ):
        """Run only a candidate whose reviewed hash is supplied."""

        if not candidate or len(candidate) > MAX_SOURCE_BYTES:
            raise ValueError("Invalid candidate size.")

        if (
            not acceptance_tests
            or len(acceptance_tests) > MAX_SOURCE_BYTES
        ):
            raise ValueError("Invalid acceptance test size.")

        if (
            not expected_tests
            or len(set(expected_tests)) != len(expected_tests)
        ):
            raise ValueError("Invalid expected test names.")

        actual_hash = hashlib.sha256(candidate).hexdigest()

        if actual_hash != reviewed_sha256:
            raise ValueError("Reviewed candidate hash mismatch.")

        candidate_text = candidate.decode("utf-8")
        acceptance_text = acceptance_tests.decode("utf-8")

        self.verify_image()

        result = self._execute(
            candidate_text,
            acceptance_text,
        )

        output = result.stdout + result.stderr

        return parse_acceptance_result(
            output=output,
            exit_code=result.returncode,
            expected_tests=expected_tests,
            candidate_sha256=actual_hash,
        )


def parse_acceptance_result(
    *,
    output,
    exit_code,
    expected_tests,
    candidate_sha256,
):
    """Parse and validate standard unittest output."""

    matches = re.findall(
        r"^(test_\w+)\s+\([^)]+\)\s+\.\.\.\s+(ok|FAIL|ERROR)$",
        output,
        flags=re.MULTILINE,
    )

    names = [name for name, _ in matches]

    if (
        len(names) != len(expected_tests)
        or sorted(names) != sorted(expected_tests)
    ):
        raise RuntimeError("Unexpected acceptance test selection.")

    passed = sum(status == "ok" for _, status in matches)
    failed = sum(status == "FAIL" for _, status in matches)
    errors = sum(status == "ERROR" for _, status in matches)

    expected_exit = 0 if passed == len(matches) else 1

    if exit_code != expected_exit:
        raise RuntimeError("Unexpected test process exit code.")

    return {
        "candidate_sha256": candidate_sha256,
        "execution_environment": "docker",
        "total_tests": len(matches),
        "passed": passed,
        "failed": failed,
        "errors": errors,
        "accepted": passed == len(matches),
        "exit_code": exit_code,
        "test_results": [
            {
                "test": name,
                "status": status,
            }
            for name, status in matches
        ],
        "output": output,
    }
