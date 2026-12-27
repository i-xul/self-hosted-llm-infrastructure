"""Versioned benchmark catalog for local model evaluation."""

import hashlib
import json
from pathlib import Path


CATALOG_VERSION = "1.0.0"

PROFILES = {
    "quick": {"repeats": 1, "thinking_comparison": False},
    "standard": {"repeats": 1, "thinking_comparison": False},
    "full": {"repeats": 3, "thinking_comparison": True},
}

TEXT_SUFFIXES = {
    ".md", ".py", ".json", ".txt", ".yaml", ".yml",
    ".toml", ".csv", ".ini", ".cfg",
}


def fingerprint(root, path):
    root = root.resolve()
    path = path.resolve()

    if not path.is_relative_to(root):
        raise ValueError(f"Benchmark path outside repository: {path}")

    data = path.read_bytes()

    if path.suffix.lower() in TEXT_SUFFIXES:
        data = data.replace(b"\r\n", b"\n")

    return {
        "path": path.relative_to(root).as_posix(),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def build_catalog(root):
    root = Path(root).resolve()

    prompt_dir = root / "benchmarks/prompts"
    task_dir = root / "workbench/tasks"

    prompts = sorted(prompt_dir.glob("*.md"))
    tasks = sorted(task_dir.rglob("task.md"))

    if not prompts:
        raise RuntimeError("No benchmark prompts found.")

    cases = []
    skipped_tasks = []

    for path in prompts:
        case_profiles = ["standard", "full"]

        if path.stem in {"finnish", "python", "reasoning"}:
            case_profiles.insert(0, "quick")

        cases.append({
            "id": f"prompt:{path.stem}",
            "kind": "prompt",
            "profiles": case_profiles,
            "evaluation": "manual_review",
            "thinking_eligible": path.stem.startswith("reasoning"),
            "files": [fingerprint(root, path)],
        })

    coding_count = 0

    for task in tasks:
        folder = task.parent

        acceptance = sorted(
            folder.rglob("test_acceptance.py")
        )

        if not acceptance:
            skipped_tasks.append(
                folder.relative_to(root).as_posix()
            )
            continue

        fixtures = []

        for path in sorted(folder.rglob("*")):
            if not path.is_file():
                continue

            relative = path.relative_to(folder)

            if any(
                part.startswith(".") or part == "__pycache__"
                for part in relative.parts
            ):
                continue

            if path.suffix.lower() in {".pyc", ".pyo"}:
                continue

            fixtures.append(fingerprint(root, path))

        case_profiles = ["standard", "full"]

        if coding_count == 0:
            case_profiles.insert(0, "quick")

        cases.append({
            "id": (
                "coding:"
                + folder.relative_to(task_dir).as_posix()
            ),
            "kind": "coding",
            "profiles": case_profiles,
            "evaluation": "isolated_acceptance",
            "thinking_eligible": False,
            "files": fixtures,
        })

        coding_count += 1

    if not coding_count:
        raise RuntimeError("No coding acceptance fixtures found.")

    ids = [case["id"] for case in cases]

    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate benchmark case identifiers.")

    return {
        "schema_version": 1,
        "catalog_version": CATALOG_VERSION,
        "hash_policy": "sha256-normalized-crlf-for-known-text",
        "profiles": PROFILES,
        "cases": cases,
        "skipped_tasks": skipped_tasks,
        "deferred_categories": [
            "repository_tasks",
            "self_repair",
            "cross_model_repair",
            "mutation_testing",
        ],
    }


def verify_catalog(root, catalog):
    root = Path(root).resolve()

    if catalog.get("schema_version") != 1:
        raise ValueError("Unsupported catalog schema.")

    if catalog.get("catalog_version") != CATALOG_VERSION:
        raise ValueError("Unexpected catalog version.")

    if catalog.get("profiles") != PROFILES:
        raise ValueError("Unexpected evaluation profiles.")

    cases = catalog["cases"]
    ids = set()

    if not cases:
        raise ValueError("Empty evaluation catalog.")

    for case in cases:
        if case["id"] in ids:
            raise ValueError("Duplicate benchmark case identifier.")

        ids.add(case["id"])

        if not case["files"]:
            raise ValueError("Missing benchmark fixture files.")

        for expected in case["files"]:
            actual = fingerprint(
                root,
                root / expected["path"],
            )

            if actual != expected:
                raise RuntimeError(
                    "Benchmark fixture changed: "
                    + expected["path"]
                )

    return True


def catalog_digest(catalog):
    canonical = json.dumps(
        catalog,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")

    return hashlib.sha256(canonical).hexdigest()


def build_plan(root, catalog, model, profile):
    if profile not in PROFILES:
        raise ValueError(f"Unknown evaluation profile: {profile}")

    if not isinstance(model, str) or not model.strip():
        raise ValueError("Model name required.")

    verify_catalog(root, catalog)

    settings = PROFILES[profile]
    jobs = []

    for case in catalog["cases"]:
        if profile not in case["profiles"]:
            continue

        for repeat in range(1, settings["repeats"] + 1):
            jobs.append({
                "job_id": f"{case['id']}:r{repeat}:off",
                "case_id": case["id"],
                "kind": case["kind"],
                "repeat": repeat,
                "thinking": False,
                "evaluation": case["evaluation"],
                "conditional": False,
            })

            if (
                settings["thinking_comparison"]
                and case["thinking_eligible"]
            ):
                jobs.append({
                    "job_id": f"{case['id']}:r{repeat}:on",
                    "case_id": case["id"],
                    "kind": case["kind"],
                    "repeat": repeat,
                    "thinking": True,
                    "evaluation": case["evaluation"],
                    "conditional": True,
                    "condition": "model_supports_thinking",
                })

    if not jobs:
        raise RuntimeError("No evaluation jobs selected.")

    return {
        "schema_version": 1,
        "catalog_version": catalog["catalog_version"],
        "catalog_sha256": catalog_digest(catalog),
        "model": model,
        "profile": profile,
        "status": "planned",
        "backend": "ollama",
        "generation_settings": {
            "temperature": 0,
            "seed": 42,
        },
        "job_count": len(jobs),
        "conditional_jobs": sum(
            job["conditional"] for job in jobs
        ),
        "jobs": jobs,
        "deferred_categories": catalog["deferred_categories"],
        "inference_requests": 0,
        "cloud_api_requests": 0,
    }
