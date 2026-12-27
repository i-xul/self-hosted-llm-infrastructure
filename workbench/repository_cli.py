"""Local command-line interface for Repository Workbench."""

import argparse
import json
import sys
from pathlib import Path

from workbench.repository_context import inspect_repository
from workbench.repository_context_builder import build_repository_context
from workbench.repository_worktree import (
    create_worktree,
    repository_status,
)

from workbench.repository_test_runner import (
    stage_repository_snapshot,
    run_repository_tests,
)

from workbench.repository_external import receive_external_repair

from workbench.repository_acceptance import (
    run_reviewed_candidate,
    successful_test_names,
    verify_snapshot,
)

from workbench.repository_workflow import (
    evaluate_repository_workflow,
)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save_new(path, data):
    with Path(path).open("x", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)
        file.write("\n")


def new_directory(path):
    path = Path(path).resolve()
    path.mkdir(exist_ok=False)
    return path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_external_output(output, *repositories):
    output = Path(output).resolve()

    for repository in repositories:
        require(
            not output.is_relative_to(Path(repository).resolve()),
            "Output must remain outside repository checkouts.",
        )


def show(result):
    print(json.dumps(result, indent=2, ensure_ascii=False))


def inspect_command(args):
    verify_external_output(args.output, args.repository)

    result = inspect_repository(Path(args.repository))

    save_new(args.output, result)

    show({
        "repository": result["repository"],
        "revision": result["revision"],
        "output": str(args.output),
    })

    return 0


def context_command(args):
    verify_external_output(args.output, args.repository)

    result = build_repository_context(
        Path(args.repository),
        revision=args.revision,
        task=Path(args.task_file).read_text(encoding="utf-8"),
        selected_paths=args.select,
    )

    save_new(args.output, result)

    show({
        "status": "context_created",
        "selected_files": len(result["files"]),
        "output": str(args.output),
    })

    return 0


def prepare_command(args):
    verify_external_output(args.output, args.repository)

    output = new_directory(args.output)

    result = create_worktree(
        Path(args.repository),
        revision=args.revision,
        destination=output / "checkout",
    )

    save_new(output / "worktree.json", result)

    show(result)

    return 0


def baseline_command(args):
    manifest = load(args.worktree_manifest)

    source = Path(manifest["source_path"])
    worktree = Path(manifest["worktree_path"])
    revision = manifest["revision"]

    verify_external_output(args.output, source, worktree)

    source_before = repository_status(source)
    worktree_before = repository_status(worktree)

    require(not worktree_before, "Worktree is not clean.")

    for repository in (source, worktree):
        require(
            inspect_repository(repository)["revision"] == revision,
            "Repository revision mismatch.",
        )

    output = new_directory(args.output)
    snapshot = output / "snapshot"

    snapshot_manifest = stage_repository_snapshot(
        worktree,
        revision=revision,
        destination=snapshot,
    )

    save_new(
        output / "snapshot-manifest.json",
        snapshot_manifest,
    )

    verify_snapshot(snapshot, snapshot_manifest["files"])

    try:
        result = run_repository_tests(
            snapshot,
            timeout=args.timeout,
        )

        save_new(output / "baseline-result.json", result)

    finally:
        verify_snapshot(snapshot, snapshot_manifest["files"])

        require(
            repository_status(source) == source_before,
            "Source checkout changed.",
        )

        require(
            repository_status(worktree) == worktree_before,
            "Worktree changed.",
        )

        for repository in (source, worktree):
            require(
                inspect_repository(repository)["revision"] == revision,
                "Repository revision changed.",
            )

    show({
        "passed": result["passed"],
        "test_count": result["test_count"],
        "exit_code": result["exit_code"],
        "output": str(output),
    })

    return 0 if result["passed"] else 1


def receive_command(args):
    require(
        not Path(args.output).exists(),
        "Output directory already exists.",
    )

    result = receive_external_repair(
        package=Path(args.package).read_bytes(),
        manifest=load(args.manifest),
        parent_source=Path(args.parent).read_bytes(),
        response=Path(args.response).read_bytes(),
        expected_package_sha256=args.package_sha256,
        expected_parent_sha256=args.parent_sha256,
        expected_response_sha256=args.response_sha256,
        provider=args.provider,
    )

    output = new_directory(args.output)

    with (output / "candidate.py").open("xb") as file:
        file.write(result["source"])

    save_new(
        output / "receiver-result.json",
        result["metadata"],
    )

    show(result["metadata"])

    return 0


def accept_command(args):
    receipt_dir = Path(args.receipt)

    receipt = {
        "source": (receipt_dir / "candidate.py").read_bytes(),
        "metadata": load(
            receipt_dir / "receiver-result.json"
        ),
    }

    recorded_path = receipt['metadata'].get('candidate_path')

    if recorded_path is not None:
        require(
            recorded_path == args.candidate_path,
            'Receipt candidate path mismatch.',
        )

    manifest = load(args.worktree_manifest)
    baseline = Path(args.baseline_dir)

    result = run_reviewed_candidate(
        receipt=receipt,
        approved_sha256=args.approved_sha256,
        candidate_path=args.candidate_path,
        source_repository=Path(manifest["source_path"]),
        worktree=Path(manifest["worktree_path"]),
        baseline_manifest=load(
            baseline / "snapshot-manifest.json"
        ),
        baseline_result=load(
            baseline / "baseline-result.json"
        ),
        expected_additional_tests=load(args.expected_tests),
        output_dir=Path(args.output),
        timeout=args.timeout,
    )

    show(result)

    return 0 if result["accepted"] else 1


def quality_command(args):
    acceptance = load(
        Path(args.acceptance_dir) / "acceptance-result.json"
    )

    baseline = load(
        Path(args.baseline_dir) / "baseline-result.json"
    )

    evidence = None
    mutation_records = None
    expected_mutations = []

    if args.evidence_dir:
        require(
            args.expected_mutations is not None,
            "An explicit mutation plan is required.",
        )

        evidence_dir = Path(args.evidence_dir)

        evidence = load(
            evidence_dir / "quality-evidence-manifest.json"
        )

        mutation_records = (
            evidence_dir / "mutation-records.json"
        ).read_bytes()

        expected_mutations = load(args.expected_mutations)

    result = evaluate_repository_workflow(
        acceptance=acceptance,
        original_tests=successful_test_names(baseline),
        additional_tests=load(args.expected_tests),
        expected_mutation_ids=expected_mutations,
        evidence_manifest=evidence,
        mutation_records=mutation_records,
    )

    save_new(args.output, result)
    show(result)

    return 0


def build_parser():
    parser = argparse.ArgumentParser(
        prog="repository-workbench",
        description="Local repository development and validation.",
    )

    commands = parser.add_subparsers(
        dest="command",
        required=True,
    )

    def command(name, handler, required_options):
        sub = commands.add_parser(name)

        for option in required_options:
            sub.add_argument(
                "--" + option,
                required=True,
            )

        sub.set_defaults(handler=handler)
        return sub

    command(
        "inspect",
        inspect_command,
        ["repository", "output"],
    )

    context = command(
        "context",
        context_command,
        ["repository", "revision", "task-file", "output"],
    )

    context.add_argument(
        "--select",
        action="append",
        required=True,
    )

    command(
        "prepare",
        prepare_command,
        ["repository", "revision", "output"],
    )

    baseline = command(
        "baseline",
        baseline_command,
        ["worktree-manifest", "output"],
    )

    baseline.add_argument(
        "--timeout",
        type=int,
        default=180,
    )

    command(
        "receive",
        receive_command,
        [
            "package",
            "manifest",
            "parent",
            "response",
            "package-sha256",
            "parent-sha256",
            "response-sha256",
            "provider",
            "output",
        ],
    )

    accept = command(
        "accept",
        accept_command,
        [
            "receipt",
            "approved-sha256",
            "candidate-path",
            "worktree-manifest",
            "baseline-dir",
            "expected-tests",
            "output",
        ],
    )

    accept.add_argument(
        "--timeout",
        type=int,
        default=180,
    )

    quality = command(
        "quality",
        quality_command,
        [
            "acceptance-dir",
            "baseline-dir",
            "expected-tests",
            "output",
        ],
    )

    quality.add_argument("--evidence-dir")
    quality.add_argument("--expected-mutations")

    from workbench.repository_local import add_local_command

    add_local_command(commands)

    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        return args.handler(args)

    except (OSError, ValueError, RuntimeError, KeyError) as error:
        print(
            f"Workbench error: {error}",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
