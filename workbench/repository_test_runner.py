"""Run committed repository tests in a restricted Docker container."""

import hashlib
import re
import subprocess
import uuid
from pathlib import Path, PurePosixPath

from workbench.repository_context import git, inspect_repository
from workbench.repository_worktree import repository_status


DOCKER_IMAGE = (
    "sha256:8ecf205d1da0963036b80808e1d91b2a92"
    "c6eb305ecf9e663b5b4934e33d0f1f"
)


def safe_snapshot_path(path):
    parsed = PurePosixPath(path)

    if (
        parsed.is_absolute()
        or not parsed.parts
        or "\\" in path
        or ":" in path
        or any(
            part.lower() == ".git" or part == ".."
            for part in parsed.parts
        )
    ):
        raise ValueError(f"Unsafe snapshot path: {path}")

    return parsed


def stage_repository_snapshot(
    repository,
    *,
    revision,
    destination,
    max_total_bytes=16 * 1024 * 1024,
):
    """Export regular committed files without Git metadata."""

    repository = Path(repository).resolve(strict=True)
    destination = Path(destination).resolve()

    if destination.exists():
        raise ValueError("Snapshot destination already exists.")

    if destination.is_relative_to(repository):
        raise ValueError("Snapshot must be outside the repository.")

    inventory = inspect_repository(repository)

    if inventory["revision"] != revision:
        raise ValueError("Repository revision mismatch.")

    if repository_status(repository):
        raise ValueError("Baseline worktree must be clean.")

    manifest = {}
    total_bytes = 0
    seen_paths = set()

    destination.mkdir(parents=True, exist_ok=False)

    for item in inventory["files"]:
        path = item["path"]
        parsed = safe_snapshot_path(path)

        if (
            item["object_type"] != "blob"
            or item["mode"] not in {"100644", "100755"}
        ):
            raise ValueError(f"Unsupported Git entry: {path}")

        normalized = path.casefold()

        if normalized in seen_paths:
            raise ValueError(f"Conflicting snapshot path: {path}")

        seen_paths.add(normalized)

        size = item["size_bytes"]

        if size is None or total_bytes + size > max_total_bytes:
            raise ValueError("Snapshot size limit exceeded.")

        content = git(
            repository,
            "cat-file",
            "blob",
            item["git_object"],
        )

        if len(content) != size:
            raise RuntimeError(f"Git blob size mismatch: {path}")

        target = destination.joinpath(*parsed.parts)
        target.parent.mkdir(parents=True, exist_ok=True)

        with target.open("xb") as file:
            file.write(content)

        manifest[path] = hashlib.sha256(content).hexdigest()
        total_bytes += size

    if repository_status(repository):
        raise RuntimeError("Worktree changed during snapshot export.")

    if inspect_repository(repository)["revision"] != revision:
        raise RuntimeError("Worktree revision changed.")

    return {
        "revision": revision,
        "file_count": len(manifest),
        "total_bytes": total_bytes,
        "files": manifest,
    }


def build_docker_command(snapshot, container_name):
    snapshot = Path(snapshot).resolve(strict=True)

    if not snapshot.is_dir() or "," in str(snapshot):
        raise ValueError("Invalid snapshot directory.")

    return [
        "docker", "run",
        "--rm",
        "--pull=never",
        "--name", container_name,
        "--network", "none",
        "--read-only",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges:true",
        "--memory", "512m",
        "--cpus", "2",
        "--pids-limit", "128",
        "--user", "65534:65534",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
        "--mount",
        f"type=bind,source={snapshot},target=/workspace,readonly",
        "--workdir", "/workspace",
        "--entrypoint", "python",
        DOCKER_IMAGE,
        "-B",
        "-m", "unittest",
        "discover",
        "-s", "tests",
        "-v",
    ]


def parse_test_count(output):
    match = re.search(
        r"(?m)^Ran (\d+) tests? in ",
        output,
    )

    return int(match.group(1)) if match else 0


def run_repository_tests(snapshot, *, timeout=180):
    image = subprocess.run(
        [
            "docker", "image", "inspect",
            "--format", "{{.Id}}",
            DOCKER_IMAGE,
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )

    if image.stdout.strip() != DOCKER_IMAGE:
        raise RuntimeError("Docker image identity mismatch.")

    name = "workbench-repo-" + uuid.uuid4().hex

    command = build_docker_command(snapshot, name)

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        subprocess.run(
            ["docker", "rm", "-f", name],
            capture_output=True,
            timeout=30,
            check=False,
        )
        raise RuntimeError("Repository test execution timed out.")

    output = result.stdout + "\n" + result.stderr
    count = parse_test_count(output)

    return {
        "docker_image": DOCKER_IMAGE,
        "exit_code": result.returncode,
        "test_count": count,
        "passed": (
            result.returncode == 0
            and count > 0
        ),
        "stdout": result.stdout,
        "stderr": result.stderr,
    }
