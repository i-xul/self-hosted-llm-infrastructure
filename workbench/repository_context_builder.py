"""Build bounded coding contexts from committed Git snapshots."""

import hashlib
import json

from workbench.repository_context import git, inspect_repository


def serialize_context(context):
    return json.dumps(
        context,
        ensure_ascii=False,
        indent=2,
    ).encode("utf-8")


def build_repository_context(
    repository,
    *,
    revision,
    task,
    selected_paths,
    max_file_bytes=16384,
    max_context_bytes=32768,
):
    """Build a local context from explicitly selected regular files."""

    if not isinstance(task, str) or not task.strip():
        raise ValueError("A task description is required.")

    if max_file_bytes <= 0 or max_context_bytes <= 0:
        raise ValueError("Context limits must be positive.")

    paths = tuple(selected_paths)

    if not paths or len(paths) != len(set(paths)):
        raise ValueError("Select unique repository paths.")

    inventory = inspect_repository(repository)

    if inventory["revision"] != revision:
        raise ValueError("Repository revision mismatch.")

    indexed_files = {
        item["path"]: item
        for item in inventory["files"]
    }

    context = {
        "schema_version": 1,
        "repository": inventory["repository"],
        "revision": revision,
        "task": task.strip(),
        "files": [],
    }

    for path in paths:
        item = indexed_files.get(path)

        if item is None:
            raise ValueError(f"Unknown repository path: {path}")

        if (
            item["category"] not in {
                "python", "test", "documentation"
            }
            or not path.lower().endswith(
                (".py", ".md", ".rst")
            )
            or item["object_type"] != "blob"
            or item["mode"] not in {"100644", "100755"}
        ):
            raise ValueError(f"Ineligible context file: {path}")

        size = item["size_bytes"]

        if size is None or size > max_file_bytes:
            raise ValueError(f"File exceeds size limit: {path}")

        digest = item["git_object"]

        if (
            len(digest) not in {40, 64}
            or any(c not in "0123456789abcdef" for c in digest)
        ):
            raise ValueError("Invalid Git object identity.")

        content = git(repository, "cat-file", "blob", digest)

        if len(content) != size:
            raise RuntimeError(f"File size mismatch: {path}")

        context["files"].append({
            "path": path,
            "category": item["category"],
            "git_object": digest,
            "sha256": hashlib.sha256(content).hexdigest(),
            "size_bytes": size,
            "content": content.decode("utf-8"),
        })

        if len(serialize_context(context)) > max_context_bytes:
            raise ValueError("Repository context exceeds size limit.")

    return context
