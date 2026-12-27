"""Create separate detached Git worktrees for controlled coding tasks."""

import tempfile
from pathlib import Path

from workbench.repository_context import git, inspect_repository


def repository_status(repository):
    return git(
        repository,
        "status",
        "--porcelain",
        "--untracked-files=all",
    )


def create_worktree(
    repository,
    *,
    revision,
    destination,
):
    """Create a detached worktree without changing the source checkout."""

    repository = Path(repository).resolve(strict=True)
    destination = Path(destination).resolve()

    inventory = inspect_repository(repository)

    if inventory["revision"] != revision:
        raise ValueError("Repository revision mismatch.")

    if destination.exists():
        raise ValueError("Worktree destination already exists.")

    if destination.is_relative_to(repository):
        raise ValueError("Worktree must be outside the source repository.")

    if not destination.parent.is_dir():
        raise ValueError("Worktree parent directory does not exist.")

    before = repository_status(repository)

    with tempfile.TemporaryDirectory() as hooks:
        git(
            repository,
            "-c",
            f"core.hooksPath={Path(hooks).as_posix()}",
            "worktree",
            "add",
            "--detach",
            "--",
            str(destination),
            revision,
        )

    actual_revision = git(
        destination, "rev-parse", "HEAD"
    ).decode("ascii").strip()

    head = git(
        destination,
        "rev-parse",
        "--abbrev-ref",
        "HEAD",
    ).decode("ascii").strip()

    if actual_revision != revision:
        raise RuntimeError("Worktree revision mismatch.")

    if head != "HEAD":
        raise RuntimeError("Worktree is not detached.")

    if repository_status(destination):
        raise RuntimeError("New worktree is not clean.")

    if repository_status(repository) != before:
        raise RuntimeError("Source checkout status changed.")

    source_revision = git(
        repository, "rev-parse", "HEAD"
    ).decode("ascii").strip()

    if source_revision != revision:
        raise RuntimeError("Source repository revision changed.")

    return {
        "schema_version": 1,
        "repository": inventory["repository"],
        "source_path": str(repository),
        "worktree_path": str(destination),
        "revision": revision,
        "detached": True,
        "clean": True,
        "source_status_unchanged": True,
        "source_revision_unchanged": True,
    }
