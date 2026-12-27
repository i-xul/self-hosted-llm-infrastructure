"""Read-only inspection of committed Git repository contents."""

import os
import subprocess
from collections import Counter
from pathlib import Path


def git(repository, *arguments):
    """Run a bounded local Git inspection command."""

    environment = dict(os.environ)
    environment["GIT_OPTIONAL_LOCKS"] = "0"

    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        capture_output=True,
        check=True,
        timeout=30,
        env=environment,
    )

    return result.stdout


def classify_file(path):
    parts = path.lower().split("/")
    filename = parts[-1]

    if (
        "tests" in parts
        or filename.startswith("test_")
        or filename.endswith("_test.py")
    ):
        return "test"

    if filename.endswith((".md", ".rst")):
        return "documentation"

    if filename.endswith(".py"):
        return "python"

    if filename.endswith((".json", ".yaml", ".yml", ".toml", ".ini")):
        return "configuration"

    return "other"


def inspect_repository(repository):
    """Inspect an immutable committed snapshot without checking out files."""

    repository = Path(repository).resolve(strict=True)

    actual_root = Path(
        git(repository, "rev-parse", "--show-toplevel")
        .decode("utf-8").strip()
    ).resolve()

    if repository != actual_root:
        raise ValueError("Repository root directory required.")

    revision = git(
        repository, "rev-parse", "HEAD"
    ).decode("ascii").strip()

    tree = git(
        repository,
        "ls-tree",
        "-r",
        "-l",
        "-z",
        revision,
    )

    files = []

    for entry in tree.split(b"\0"):
        if not entry:
            continue

        metadata, raw_path = entry.split(b"\t", 1)
        mode, object_type, digest, size = metadata.split()

        path = raw_path.decode("utf-8")

        files.append({
            "path": path,
            "mode": mode.decode("ascii"),
            "object_type": object_type.decode("ascii"),
            "git_object": digest.decode("ascii"),
            "size_bytes": int(size) if size != b"-" else None,
            "category": classify_file(path),
        })

    counts = Counter(file["category"] for file in files)

    return {
        "repository": repository.name,
        "revision": revision,
        "file_count": len(files),
        "category_counts": dict(sorted(counts.items())),
        "files": files,
    }


def read_committed_document(
    repository,
    inventory,
    path,
    *,
    max_bytes=32768,
):
    """Read an explicitly selected regular documentation blob."""

    matches = [
        item for item in inventory["files"]
        if item["path"] == path
    ]

    if len(matches) != 1:
        raise ValueError("Document not found in repository snapshot.")

    item = matches[0]

    if (
        item["category"] != "documentation"
        or item["object_type"] != "blob"
        or item["mode"] not in {"100644", "100755"}
        or item["size_bytes"] is None
        or item["size_bytes"] > max_bytes
    ):
        raise ValueError("Document is not eligible for context inclusion.")

    digest = item["git_object"]

    if (
        len(digest) not in {40, 64}
        or any(c not in "0123456789abcdef" for c in digest)
    ):
        raise ValueError("Invalid Git object identity.")

    content = git(repository, "cat-file", "blob", digest)

    if len(content) != item["size_bytes"]:
        raise RuntimeError("Document size mismatch.")

    return content.decode("utf-8")
