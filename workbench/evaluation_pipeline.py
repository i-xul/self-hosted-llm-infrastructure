"""Unified local benchmark generation, review and reporting."""

import argparse
import hashlib
import json

from pathlib import Path
from uuid import uuid4

from workbench.coding_loop import extract_candidate
from workbench.evaluation_catalog import build_plan, verify_catalog
from workbench.evaluation_engine import (
    local_identity,
    run_prompt_jobs,
    supports_benchmark_model,
)
from workbench.evaluation_coding import (
    reviewed_candidate,
    supports_coding_case,
)
from workbench.evaluation_multifile import (
    CASE_ID,
    extract_multifile_candidate,
)
from workbench.evaluation_repair import (
    prepare_repair,
    run_self_repair,
)
from workbench.evaluation_repair_router import route_repair
from workbench.evaluation_report import read_checkpoint
from workbench.evaluation_quality_report import (
    build_combined_report,
    write_combined_report,
)
from workbench.resource_admission import (
    generate_guarded_profile_local,
    read_snapshot,
)


def read_json(path):
    return json.loads(
        Path(path).read_text(encoding="utf-8")
    )


def save_json(path, data):
    with Path(path).open("x", encoding="utf-8") as file:
        json.dump(
            data,
            file,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )
        file.write("\n")


def job_key(job_id):
    return hashlib.sha256(
        job_id.encode("utf-8")
    ).hexdigest()


def export_candidate(output, record):
    """Export reviewed-source material without executing it."""

    result = record["result"]
    job_id = record["job_id"]

    if record["job"]["case_id"] == CASE_ID:
        sources, _, manifest, _ = extract_multifile_candidate(
            result["response"]
        )
    else:
        source = extract_candidate(result["response"])
        sources = {"candidate.py": source}
        manifest = hashlib.sha256(source).hexdigest()

    if manifest != result["candidate_sha256"]:
        raise RuntimeError("Candidate identity mismatch.")

    directory = (
        output / "review" / job_id.replace(":", "-")
    )

    directory.mkdir(parents=True, exist_ok=True)

    for name, source in sources.items():
        path = directory / (name + ".txt")

        if path.exists():
            if path.read_bytes() != source:
                raise RuntimeError("Existing review source changed.")
        else:
            with path.open("xb") as file:
                file.write(source)

    return {
        "job_id": job_id,
        "candidate_sha256": manifest,
        "review_directory": str(directory),
        "candidate_executed": False,
    }



def pipeline_repairs(
    root,
    catalog,
    output,
    checkpoint,
    evaluated,
    base_entries,
    dataset_kind,
    *,
    repair_job=None,
    repair_approval=None,
    identity=local_identity,
    generate=generate_guarded_profile_local,
    snapshot_reader=read_snapshot,
    runner=None,
):
    """Manage bounded repair rounds with explicit source approval."""

    def directory(job_id):
        return output / "repairs" / job_key(job_id)

    def scan():
        items = []
        entries = list(base_entries)
        events = []

        for job_id in evaluated:
            base = directory(job_id)

            self_db = base / "self.sqlite3"
            self_summary = base / "self-summary.json"
            routing = base / "routing"

            databases = []

            if self_db.exists():
                if not self_summary.is_file():
                    raise RuntimeError(
                        "Interrupted self-repair requires recovery."
                    )

                databases.append(("self", self_db))

            if self_summary.exists():
                events.append(read_json(self_summary))

            if routing.exists():
                summary = routing / "routing.json"

                if not summary.is_file():
                    raise RuntimeError(
                        "Interrupted repair routing requires recovery."
                    )

                route = read_json(summary)
                events.append(route)

                for attempt in route["attempts"]:
                    number = attempt["attempt"]

                    if type(number) is not int or not 1 <= number <= 3:
                        raise RuntimeError("Invalid routing attempt.")

                    db = routing / f"attempt-{number}.sqlite3"

                    if not db.is_file():
                        raise FileNotFoundError(db)

                    databases.append((f"route-{number}", db))

            for label, db in databases:
                _, _, records = read_checkpoint(db)

                record = next(
                    row for row in records
                    if row["job_id"] == job_id
                )

                acceptance_path = db.with_suffix(
                    ".acceptance.json"
                )

                acceptance = None

                if acceptance_path.exists():
                    acceptance = read_json(acceptance_path)

                    prepare_repair(
                        root, catalog, db, acceptance
                    )

                    if acceptance["job_id"] != job_id:
                        raise RuntimeError("Repair job mismatch.")

                entry = {
                    "checkpoint": str(db),
                    "dataset_kind": dataset_kind,
                    "acceptances": (
                        [str(acceptance_path)]
                        if acceptance is not None
                        else []
                    ),
                }

                entries.append(entry)

                result = record["result"] or {}

                items.append({
                    "repair_id": f"{job_id}@{label}",
                    "job_id": job_id,
                    "label": label,
                    "checkpoint": db,
                    "acceptance_path": acceptance_path,
                    "acceptance": acceptance,
                    "record": record,
                    "review_required": (
                        record["status"] == "completed"
                        and result.get("quality_status")
                        == "review_required"
                        and acceptance is None
                    ),
                })

        # Verify repair lineage before any further execution.
        build_combined_report(root, catalog, entries)

        return items, entries, events

    items, entries, events = scan()

    if repair_approval is not None:

        repair_id, digest = repair_approval

        matches = [
            item for item in items
            if item["repair_id"] == repair_id
        ]

        if len(matches) != 1:
            raise ValueError("Unknown repair approval target.")

        item = matches[0]
        record = item["record"]
        result = record["result"] or {}

        if result.get("candidate_sha256") != digest:
            raise ValueError("Repair approval hash mismatch.")

        if item["acceptance"] is None:

            if not item["review_required"]:
                raise ValueError("Repair candidate is not reviewable.")

            acceptance = reviewed_candidate(
                root,
                catalog,
                item["checkpoint"],
                item["job_id"],
                digest,
                runner=runner,
            )

            save_json(
                item["acceptance_path"],
                acceptance,
            )

    if repair_job is not None:

        if repair_job not in evaluated:
            raise ValueError(
                "Original candidate must be acceptance-tested first."
            )

        original = evaluated[repair_job]

        related = [
            item for item in items
            if item["job_id"] == repair_job
        ]

        accepted = (
            original["evaluation"]["accepted"]
            or any(
                item["acceptance"] is not None
                and item["acceptance"]["evaluation"]["accepted"]
                for item in related
            )
        )

        waiting = any(
            item["review_required"]
            for item in related
        )

        if not accepted and not waiting:

            base = directory(repair_job)
            base.mkdir(parents=True, exist_ok=True)

            self_db = base / "self.sqlite3"
            self_summary = base / "self-summary.json"

            if not self_db.exists():

                result = run_self_repair(
                    root,
                    catalog,
                    checkpoint,
                    original,
                    self_db,
                    identity=identity,
                    generate=generate,
                )

                save_json(self_summary, result)

                if result["status"] == "review_required":
                    waiting = True

            if not waiting and not (base / "routing").exists():

                source_db = checkpoint
                source_acceptance = original

                # Promote only an acceptance-tested improvement.
                for item in related:
                    acceptance = item["acceptance"]

                    if (
                        item["label"] == "self"
                        and acceptance is not None
                        and acceptance["evaluation"]["passed"]
                        > source_acceptance["evaluation"]["passed"]
                    ):
                        source_db = item["checkpoint"]
                        source_acceptance = acceptance

                route_repair(
                    root,
                    catalog,
                    source_db,
                    source_acceptance,
                    base / "routing",
                    profile="quality-fallback",
                    max_attempts=2,
                    identity=identity,
                    generate=generate,
                    snapshot_reader=snapshot_reader,
                )

    items, entries, events = scan()

    pending = []
    accepted_jobs = set()
    history = []

    for item in items:

        if item["review_required"]:
            review = export_candidate(
                directory(item["job_id"]) / item["label"],
                item["record"],
            )

            pending.append({
                **review,
                "repair_id": item["repair_id"],
            })

        acceptance = item["acceptance"]
        result = item["record"]["result"] or {}

        if acceptance and acceptance["evaluation"]["accepted"]:
            accepted_jobs.add(item["job_id"])

        history.append({
            "repair_id": item["repair_id"],
            "model": result.get("model"),
            "status": item["record"]["status"],
            "quality_status": result.get("quality_status"),
            "accepted": (
                acceptance["evaluation"]["accepted"]
                if acceptance is not None else None
            ),
            "passed_tests": (
                acceptance["evaluation"]["passed"]
                if acceptance is not None else None
            ),
        })

    return {
        "entries": entries,
        "pending": pending,
        "accepted_jobs": accepted_jobs,
        "history": history,
        "events": events,
    }


def run_pipeline(
    root,
    catalog,
    model,
    profile,
    output,
    *,
    run=False,
    max_jobs=None,
    approvals=(),
    repair_job=None,
    repair_approval=None,
    dataset_kind="live",
    identity=local_identity,
    generate=generate_guarded_profile_local,
    snapshot_reader=read_snapshot,
    runner=None,
):
    """Run generation, explicit acceptance and bounded repairs."""

    if not supports_benchmark_model(model):
        raise ValueError(f"Unsupported benchmark model: {model}")

    if dataset_kind not in {"live", "simulation"}:
        raise ValueError("Invalid dataset kind.")

    if sum((
        bool(run),
        bool(approvals),
        repair_job is not None,
        repair_approval is not None,
    )) > 1:
        raise ValueError("Pipeline actions must be separate.")

    root = Path(root).resolve()
    output = Path(output).resolve()

    verify_catalog(root, catalog)

    plan = build_plan(root, catalog, model, profile)

    if max_jobs is None:
        max_jobs = len(plan["jobs"])

    if type(max_jobs) is not int or max_jobs < 1:
        raise ValueError("Invalid maximum job count.")

    checkpoint = output / "checkpoint.sqlite3"
    settings_path = output / "pipeline-settings.json"

    settings = {
        "schema_version": 1,
        "model": model,
        "profile": profile,
        "dataset_kind": dataset_kind,
    }

    if output.exists():
        if not settings_path.is_file():
            raise RuntimeError("Existing directory is not a pipeline.")

        if read_json(settings_path) != settings:
            raise RuntimeError("Pipeline settings mismatch.")

    else:
        if not run:
            raise FileNotFoundError("Pipeline has not been initialized.")

        output.mkdir(parents=True)
        save_json(settings_path, settings)

    if checkpoint.exists():
        stored, _, records = read_checkpoint(checkpoint)

        if any(stored.get(k) != v for k, v in plan.items()):
            raise RuntimeError("Stored benchmark plan mismatch.")

        if any(row["status"] == "running" for row in records):
            raise RuntimeError(
                "Interrupted job requires explicit checkpoint recovery."
            )

    generation_runs = []

    if run:
        remaining = max_jobs

        for coding_only in (False, True):

            if remaining <= 0:
                break

            execution = run_prompt_jobs(
                root,
                catalog,
                plan,
                checkpoint,
                max_jobs=remaining,
                coding_only=coding_only,
                identity=identity,
                generate=generate,
            )

            generation_runs.append(execution)

            remaining -= execution["executions_completed_this_run"]

            if execution["stop_reason"] in {
                "resource_blocked",
                "execution_failed",
                "time_budget",
            }:
                break

    if not checkpoint.is_file():
        raise FileNotFoundError(checkpoint)

    _, _, records = read_checkpoint(checkpoint)

    candidates = {
        row["job_id"]: row
        for row in records
        if row["status"] == "completed"
        and row["job"]["kind"] == "coding"
        and (row["result"] or {}).get("quality_status")
        == "review_required"
    }

    evidence_dir = output / "acceptance"
    evidence_dir.mkdir(exist_ok=True)

    evaluated = {}
    evidence_paths = []

    for path in sorted(evidence_dir.glob("*.json")):
        acceptance = read_json(path)

        prepared = prepare_repair(
            root, catalog, checkpoint, acceptance
        )

        job_id = prepared["job"]["job_id"]

        if path.name != job_key(job_id) + ".json":
            raise RuntimeError("Unexpected acceptance filename.")

        if job_id in evaluated:
            raise RuntimeError("Duplicate acceptance evidence.")

        evaluated[job_id] = acceptance
        evidence_paths.append(str(path))

    approvals = tuple(approvals)

    if len({job for job, _ in approvals}) != len(approvals):
        raise ValueError("Duplicate approval.")

    # Validate all supplied approvals before any Docker execution.
    for job_id, digest in approvals:

        if job_id not in candidates:
            raise ValueError("Unknown or unreviewable candidate.")

        if candidates[job_id]["result"]["candidate_sha256"] != digest:
            raise ValueError("Approval hash mismatch.")

    for job_id, digest in approvals:

        if job_id in evaluated:
            continue

        acceptance = reviewed_candidate(
            root,
            catalog,
            checkpoint,
            job_id,
            digest,
            runner=runner,
        )

        path = evidence_dir / (job_key(job_id) + ".json")

        save_json(path, acceptance)

        evaluated[job_id] = acceptance
        evidence_paths.append(str(path))

    pending_review = [
        export_candidate(output, record)
        for job_id, record in candidates.items()
        if job_id not in evaluated
    ]

    repair_required = [
        job_id
        for job_id, acceptance in evaluated.items()
        if not acceptance["evaluation"]["accepted"]
    ]

    repairs = pipeline_repairs(
        root,
        catalog,
        output,
        checkpoint,
        evaluated,
        [{
            "checkpoint": str(checkpoint),
            "dataset_kind": dataset_kind,
            "acceptances": evidence_paths,
        }],
        dataset_kind,
        repair_job=repair_job,
        repair_approval=repair_approval,
        identity=identity,
        generate=generate,
        snapshot_reader=snapshot_reader,
        runner=runner,
    )

    repair_required = [
        job_id for job_id in repair_required
        if job_id not in repairs["accepted_jobs"]
    ]

    report_dir = output / "reports" / uuid4().hex

    combined = write_combined_report(
        root,
        catalog,
        repairs["entries"],
        report_dir,
    )

    progress = combined["checkpoints"][0]["progress"]

    summary = {
        "model": model,
        "profile": profile,
        "dataset_kind": dataset_kind,
        "checkpoint": str(checkpoint),
        "generation_runs": generation_runs,
        "executions_this_run": sum(
            item["executions_completed_this_run"]
            for item in generation_runs
        ),
        "progress": progress,
        "pending_review": pending_review,
        "repair_required": repair_required,
        "pending_repair_review": repairs["pending"],
        "repair_history": repairs["history"],
        "repair_events": repairs["events"],
        "quality": combined["quality_groups"],
        "deferred_pending_jobs": [
            row["job_id"]
            for row in records
            if row["status"] == "pending"
            and (
                row["job"].get("thinking")
                or (
                    row["job"]["kind"] == "coding"
                    and not supports_coding_case(
                        row["job"]["case_id"]
                    )
                )
            )
        ],
        "report_directory": str(report_dir),
        "cloud_api_requests": 0,
    }

    save_json(report_dir / "pipeline-summary.json", summary)

    return summary


def main():
    parser = argparse.ArgumentParser(
        description="Unified local model benchmark pipeline."
    )

    parser.add_argument("--model", required=True)

    parser.add_argument(
        "--profile",
        choices=("quick", "standard", "full"),
        default="quick",
    )

    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--max-jobs", type=int)

    parser.add_argument(
        "--approve",
        action="append",
        default=[],
        metavar="JOB_ID=SHA256",
    )

    parser.add_argument("--repair-job")

    parser.add_argument(
        "--approve-repair",
        metavar="REPAIR_ID=SHA256",
    )

    args = parser.parse_args()

    repair_approval = None

    if args.approve_repair is not None:
        repair_id, separator, digest = (
            args.approve_repair.partition("=")
        )

        if not separator or not repair_id or len(digest) != 64:
            parser.error("Repair approval requires REPAIR_ID=SHA256.")

        repair_approval = (repair_id, digest)

    approvals = []

    for value in args.approve:
        job_id, separator, digest = value.partition("=")

        if not separator or not job_id or len(digest) != 64:
            parser.error("Approval must use JOB_ID=SHA256.")

        approvals.append((job_id, digest))

    root = Path(__file__).resolve().parents[1]

    catalog = read_json(
        root / "workbench/evaluation_catalog.json"
    )

    summary = run_pipeline(
        root,
        catalog,
        args.model,
        args.profile,
        args.output,
        run=args.run,
        max_jobs=args.max_jobs,
        approvals=approvals,
        repair_job=args.repair_job,
        repair_approval=repair_approval,
    )

    print(json.dumps(
        summary,
        indent=2,
        ensure_ascii=False,
    ))


if __name__ == "__main__":
    main()
