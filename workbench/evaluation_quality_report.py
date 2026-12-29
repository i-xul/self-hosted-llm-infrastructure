"""Combined read-only quality and performance reporting."""

import argparse
import json

from pathlib import Path

from workbench.evaluation_report import (
    build_report,
    read_checkpoint,
    cell,
)
from workbench.evaluation_repair import prepare_repair


def build_combined_report(root, catalog, entries):
    """Combine checkpoint metrics and verified acceptance evidence."""

    datasets = []
    evidence = {}
    groups = {}
    seen = set()

    for entry in entries:
        checkpoint = Path(entry["checkpoint"]).resolve()
        kind = entry["dataset_kind"]

        if kind not in {"live", "simulation"}:
            raise ValueError("Explicit dataset classification required.")

        if checkpoint in seen:
            raise ValueError("Duplicate checkpoint.")

        seen.add(checkpoint)

        plan, digest, records = read_checkpoint(checkpoint)

        if any(row["status"] == "running" for row in records):
            raise RuntimeError("Checkpoint is still active.")

        identity = plan.get("model_identity") or {}

        if kind == "live" and identity.get("ollama_version") in {
            "reference-validation",
            "test-version",
        }:
            raise ValueError("Simulation cannot be classified as live.")

        report = build_report(
            checkpoint,
            dataset_kind=kind,
        )

        if report["plan_sha256"] != digest:
            raise RuntimeError("Checkpoint plan changed.")

        validated = {}

        for filename in entry.get("acceptances", []):
            path = Path(filename).resolve()

            acceptance = json.loads(
                path.read_text(encoding="utf-8")
            )

            prepared = prepare_repair(
                root,
                catalog,
                checkpoint,
                acceptance,
            )

            job_id = acceptance["job_id"]

            if job_id in validated:
                raise ValueError("Duplicate acceptance evidence.")

            evaluation = acceptance["evaluation"]

            validated[job_id] = {
                "path": str(path),
                "candidate_sha256": acceptance["candidate_sha256"],
                "accepted": evaluation["accepted"],
                "passed": evaluation["passed"],
                "total_tests": evaluation["total_tests"],
                "failed": evaluation["failed"],
                "errors": evaluation["errors"],
            }

            evidence[(checkpoint, job_id)] = {
                "parent": prepared["parent"],
                "dataset_kind": kind,
                "model": plan["model"],
                "model_identity": identity,
            }

        datasets.append({
            "checkpoint": checkpoint,
            "dataset_kind": kind,
            "model": plan["model"],
            "records": records,
            "validated": validated,
            "report": report,
        })

    output = []

    for dataset in datasets:
        checkpoint = dataset["checkpoint"]
        kind = dataset["dataset_kind"]
        model = dataset["model"]
        accepted_rows = []

        for record in dataset["records"]:
            result = record["result"] or {}
            job_id = record["job_id"]
            acceptance = dataset["validated"].get(job_id)

            if record["job"]["kind"] != "coding":
                continue

            if record["status"] != "completed":
                continue

            phase = "initial"
            source_model = model

            parent = result.get("repair_parent")

            if parent:
                parent_key = (
                    Path(parent["checkpoint"]).resolve(),
                    parent["job_id"],
                )

                if parent_key not in evidence:
                    raise RuntimeError(
                        "Repair parent acceptance evidence missing."
                    )

                original = evidence[parent_key]

                if parent_key == (checkpoint, job_id):
                    raise RuntimeError("Self-referencing repair parent.")

                if original["dataset_kind"] != kind:
                    raise RuntimeError("Repair dataset mismatch.")

                if parent["job_id"] != job_id:
                    raise RuntimeError("Repair job identity mismatch.")

                expected = original["parent"]

                for key in (
                    "checkpoint_plan_sha256",
                    "candidate_sha256",
                    "acceptance_sha256",
                    "passed",
                    "total_tests",
                ):
                    if parent.get(key) != expected[key]:
                        raise RuntimeError(
                            f"Repair parent mismatch: {key}"
                        )

                source_model = original["model"]

                if (
                    "source_model" in parent
                    and parent["source_model"] != source_model
                ):
                    raise RuntimeError("Source model mismatch.")

                if (
                    "source_model_identity" in parent
                    and parent["source_model_identity"]
                    != original["model_identity"]
                ):
                    raise RuntimeError("Source model identity mismatch.")

                phase = (
                    "self_repair"
                    if model == source_model
                    else "cross_model_repair"
                )

                if result.get("repair_kind", phase) != phase:
                    raise RuntimeError("Repair classification mismatch.")

            row = {
                "job_id": job_id,
                "phase": phase,
                "source_model": source_model,
                "model": model,
                "generation_quality": result.get("quality_status"),
                "acceptance": acceptance,
            }

            accepted_rows.append(row)

            key = (kind, model, phase)

            group = groups.setdefault(key, {
                "dataset_kind": kind,
                "model": model,
                "phase": phase,
                "completed_candidates": 0,
                "evaluated_candidates": 0,
                "accepted_candidates": 0,
                "passed_tests": 0,
                "total_tests": 0,
            })

            group["completed_candidates"] += 1

            if acceptance is not None:
                group["evaluated_candidates"] += 1
                group["accepted_candidates"] += int(
                    acceptance["accepted"]
                )
                group["passed_tests"] += acceptance["passed"]
                group["total_tests"] += acceptance["total_tests"]

        output.append({
            **dataset["report"],
            "coding_quality": accepted_rows,
        })

    return {
        "report_version": "1.0.0",
        "checkpoint_count": len(output),
        "quality_groups": list(groups.values()),
        "checkpoints": output,
        "limitations": [
            "Live and simulated datasets are reported separately.",
            "Dataset classification is supplied by the caller.",
            "Acceptance evidence is structurally verified.",
            "Docker acceptance is not rerun by this report.",
            "Repair scores are not added to initial model scores.",
            "Missing acceptance evidence is not counted as failure.",
            "Prompt quality still requires separate assessment.",
        ],
    }


def render_combined_markdown(report):
    lines = [
        "# Combined Model Evaluation Report",
        "",
        "## Coding Quality",
        "",
        "| Dataset | Model | Phase | Accepted candidates | Tests |",
        "|---|---|---|---:|---:|",
    ]

    for row in report["quality_groups"]:
        candidates = (
            f"{row['accepted_candidates']}/"
            f"{row['evaluated_candidates']}"
            if row["evaluated_candidates"] else "N/A"
        )

        tests = (
            f"{row['passed_tests']}/{row['total_tests']}"
            if row["total_tests"] else "N/A"
        )

        values = (
            row["dataset_kind"],
            row["model"],
            row["phase"],
            candidates,
            tests,
        )

        lines.append(
            "| " + " | ".join(cell(v) for v in values) + " |"
        )

    lines.extend([
        "",
        "## Performance by Checkpoint",
        "",
        "| Dataset | Model | Completed | Tokens | tok/s | Seconds |",
        "|---|---|---:|---:|---:|---:|",
    ])

    for row in report["checkpoints"]:
        performance = row["performance"]
        progress = row["progress"]

        values = (
            row["dataset_kind"],
            row["model"],
            f"{progress['completed']}/{progress['total']}",
            performance["total_generated_tokens"],
            performance["weighted_generation_speed"],
            performance["total_client_duration_seconds"],
        )

        lines.append(
            "| " + " | ".join(cell(v) for v in values) + " |"
        )

    lines.extend(["", "## Limitations", ""])

    for limitation in report["limitations"]:
        lines.append(f"- {limitation}")

    return "\n".join(lines) + "\n"


def write_combined_report(root, catalog, entries, output):
    report = build_combined_report(root, catalog, entries)

    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)

    (output / "report.json").write_text(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        ) + "\n",
        encoding="utf-8",
    )

    (output / "report.md").write_text(
        render_combined_markdown(report),
        encoding="utf-8",
    )

    return report


def main():
    parser = argparse.ArgumentParser(
        description="Combined quality and performance reporting."
    )

    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)

    args = parser.parse_args()

    root = Path(__file__).resolve().parents[1]

    catalog = json.loads(
        (root / "workbench/evaluation_catalog.json")
        .read_text(encoding="utf-8")
    )

    entries = json.loads(
        args.manifest.read_text(encoding="utf-8")
    )

    report = write_combined_report(
        root, catalog, entries, args.output
    )

    print(json.dumps(
        report["quality_groups"],
        indent=2,
    ))


if __name__ == "__main__":
    main()
