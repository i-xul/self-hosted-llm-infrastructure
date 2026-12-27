"""Read-only reports for unified model evaluation checkpoints."""

import argparse
import hashlib
import json
import sqlite3

from collections import Counter
from contextlib import closing
from pathlib import Path
from statistics import mean

from workbench.evaluation_checkpoint import canonical_json


REPORT_VERSION = "1.0.0"

STATUSES = (
    "pending",
    "running",
    "completed",
    "failed",
    "skipped",
)


def read_checkpoint(path):
    """Read one consistent checkpoint snapshot without writing."""

    path = Path(path).resolve()

    if not path.is_file():
        raise FileNotFoundError(path)

    with closing(sqlite3.connect(
        path.as_uri() + "?mode=ro",
        uri=True,
        timeout=30,
    )) as database:

        database.execute("BEGIN")

        metadata = database.execute(
            "SELECT plan_sha256, plan_json "
            "FROM metadata WHERE id = 1"
        ).fetchone()

        if metadata is None:
            raise RuntimeError("Checkpoint metadata missing.")

        digest, encoded = metadata

        calculated = hashlib.sha256(
            encoded.encode("utf-8")
        ).hexdigest()

        if digest != calculated:
            raise RuntimeError("Checkpoint plan integrity failed.")

        plan = json.loads(encoded)

        rows = database.execute(
            "SELECT job_id, job_json, status, attempts, result_json "
            "FROM jobs ORDER BY ordinal"
        ).fetchall()

        manifest = [
            (job["job_id"], canonical_json(job))
            for job in plan["jobs"]
        ]

        if [(row[0], row[1]) for row in rows] != manifest:
            raise RuntimeError("Checkpoint job manifest mismatch.")

        records = []

        for job_id, job_json, status, attempts, result in rows:

            if status not in STATUSES:
                raise RuntimeError(
                    f"Unexpected job status: {status}"
                )

            records.append({
                "job_id": job_id,
                "job": json.loads(job_json),
                "status": status,
                "attempts": attempts,
                "result": json.loads(result) if result else None,
            })

    return plan, digest, records


def build_report(checkpoint, *, dataset_kind="unspecified"):
    """Build metrics without assigning unsupported quality scores."""

    if dataset_kind not in {"live", "simulation", "unspecified"}:
        raise ValueError("Invalid dataset kind.")

    plan, digest, records = read_checkpoint(checkpoint)

    counts = Counter()

    answer_counts = Counter()
    quality_counts = Counter()

    jobs = []

    for record in records:
        status = record["status"]

        counts[status] += 1

        result = record["result"] or {}
        response = result.get("response") or {}

        if not isinstance(response, dict):
            response = {}

        tokens = response.get("eval_count")
        eval_ns = response.get("eval_duration")
        load_ns = response.get("load_duration")

        speed = None

        if (
            type(tokens) is int
            and tokens >= 0
            and type(eval_ns) is int
            and eval_ns > 0
        ):
            speed = tokens / (eval_ns / 1_000_000_000)

        complete = result.get("answer_complete")
        quality = result.get("quality_status")

        if status == "completed":
            if complete is True:
                answer_counts["complete"] += 1
            elif complete is False:
                answer_counts["incomplete"] += 1
            else:
                answer_counts["unknown"] += 1

            quality_counts[quality or "not_assessed"] += 1

        jobs.append({
            "job_id": record["job_id"],
            "case_id": record["job"].get("case_id"),
            "kind": record["job"].get("kind"),
            "thinking": record["job"].get("thinking"),
            "status": status,
            "attempts": record["attempts"],
            "answer_complete": complete,
            "quality_status": quality,
            "generated_tokens": tokens,
            "generation_duration_seconds": (
                eval_ns / 1_000_000_000
                if isinstance(eval_ns, int)
                else None
            ),
            "load_duration_seconds": (
                load_ns / 1_000_000_000
                if isinstance(load_ns, int)
                else None
            ),
            "generation_speed": speed,
            "client_duration_seconds": result.get(
                "client_duration_seconds"
            ),
            "finish_reason": response.get("done_reason"),
            "error": result.get("error"),
        })

    completed = [
        job for job in jobs
        if job["status"] == "completed"
    ]

    measured = [
        job for job in completed
        if job["generation_speed"] is not None
    ]

    token_values = [
        job["generated_tokens"]
        for job in completed
        if type(job["generated_tokens"]) is int
        and job["generated_tokens"] >= 0
    ]

    duration_values = [
        job["client_duration_seconds"]
        for job in completed
        if isinstance(job["client_duration_seconds"], (int, float))
    ]

    measured_tokens = sum(
        job["generated_tokens"]
        for job in measured
    )

    measured_seconds = sum(
        job["generation_duration_seconds"]
        for job in measured
    )

    total = len(records)

    return {
        "report_version": REPORT_VERSION,
        "dataset_kind": dataset_kind,
        "checkpoint": str(Path(checkpoint).resolve()),
        "plan_sha256": digest,
        "catalog_version": plan.get("catalog_version"),
        "catalog_sha256": plan.get("catalog_sha256"),
        "model": plan["model"],
        "profile": plan["profile"],
        "model_identity": plan.get("model_identity"),
        "execution_settings": plan.get(
            "execution_settings", {}
        ),
        "progress": {
            "total": total,
            **{
                status: counts[status]
                for status in STATUSES
            },
            "completion_percent": round(
                100 * counts["completed"] / total, 2
            ) if total else 0,
        },
        "answers": {
            name: answer_counts[name]
            for name in ("complete", "incomplete", "unknown")
        },
        "quality": dict(quality_counts),
        "performance": {
            "measured_generation_jobs": len(measured),
            "jobs_with_token_counts": len(token_values),
            "jobs_with_client_durations": len(duration_values),
            "total_generated_tokens": (
                sum(token_values) if token_values else None
            ),
            "mean_generation_speed": (
                mean(
                    job["generation_speed"]
                    for job in measured
                )
                if measured else None
            ),
            "weighted_generation_speed": (
                measured_tokens / measured_seconds
                if measured_seconds else None
            ),
            "total_client_duration_seconds": (
                sum(duration_values)
                if duration_values else None
            ),
            "mean_client_duration_seconds": (
                mean(duration_values)
                if duration_values else None
            ),
        },
        "total_recorded_attempts": sum(
            job["attempts"] for job in jobs
        ),
        "jobs": jobs,
        "deferred_categories": plan.get(
            "deferred_categories", []
        ),
        "limitations": [
            "Completed execution does not imply correct answers.",
            "Incomplete answers are reported separately.",
            "Missing metrics are not treated as zero.",
            "Client duration excludes some runner overhead.",
            "Dataset classification is supplied by the caller.",
        ],
    }


def display(value, decimals=2):
    if value is None:
        return "N/A"

    if isinstance(value, float):
        return f"{value:.{decimals}f}"

    return str(value)


def cell(value):
    return (
        display(value)
        .replace("|", " / ")
        .replace(chr(10), " ")
        .replace(chr(13), " ")
    )


def render_markdown(report):
    """Produce a readable model evaluation report."""

    progress = report["progress"]
    performance = report["performance"]
    identity = report["model_identity"] or {}

    lines = [
        "# Unified Model Evaluation Report",
        "",
        f"- Model: {report['model']}",
        f"- Profile: {report['profile']}",
        f"- Dataset: {report['dataset_kind']}",
        f"- Model digest: {identity.get('digest', 'N/A')}",
        f"- Ollama: {identity.get('ollama_version', 'N/A')}",
        f"- Catalog version: {report['catalog_version']}",
        "",
        "## Execution Progress",
        "",
        "| Metric | Value |",
        "|---|---:|",
    ]

    for name in (
        "total",
        "completed",
        "pending",
        "running",
        "failed",
        "skipped",
        "completion_percent",
    ):
        lines.append(
            f"| {name} | {display(progress[name])} |"
        )

    lines.extend([
        "",
        "## Performance",
        "",
        "| Metric | Value |",
        "|---|---:|",
    ])

    for name, value in performance.items():
        lines.append(
            f"| {name} | {display(value)} |"
        )

    lines.extend([
        "",
        "## Answer Completion",
        "",
    ])

    for name, count in report["answers"].items():
        lines.append(f"- {name}: {count}")

    lines.extend([
        "",
        "## Quality Assessment",
        "",
    ])

    if report["quality"]:
        for status, count in sorted(report["quality"].items()):
            lines.append(f"- {status}: {count}")
    else:
        lines.append("- No completed answers assessed.")

    lines.extend([
        "",
        "## Individual Jobs",
        "",
        "| Job | Status | Attempts | Tokens | tok/s | Seconds |",
        "|---|---|---:|---:|---:|---:|",
    ])

    for job in report["jobs"]:
        values = (
            job["job_id"],
            job["status"],
            job["attempts"],
            job["generated_tokens"],
            job["generation_speed"],
            job["client_duration_seconds"],
        )

        lines.append(
            "| " + " | ".join(cell(value) for value in values) + " |"
        )

    lines.extend([
        "",
        "## Execution Settings",
        "",
    ])

    for name, value in report["execution_settings"].items():
        lines.append(f"- {name}: {value}")

    lines.extend([
        "",
        "## Deferred Categories",
        "",
    ])

    for category in report["deferred_categories"]:
        lines.append(f"- {category}")

    lines.extend([
        "",
        "## Limitations",
        "",
    ])

    for limitation in report["limitations"]:
        lines.append(f"- {limitation}")

    return chr(10).join(lines) + chr(10)


def write_reports(checkpoint, output, *, dataset_kind="unspecified"):
    report = build_report(
        checkpoint,
        dataset_kind=dataset_kind,
    )

    output = Path(output)

    output.mkdir(parents=True, exist_ok=False)

    (output / "report.json").write_text(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        ) + chr(10),
        encoding="utf-8",
    )

    (output / "report.md").write_text(
        render_markdown(report),
        encoding="utf-8",
    )

    return report


def main():
    parser = argparse.ArgumentParser(
        description="Generate read-only evaluation reports."
    )

    parser.add_argument(
        "--checkpoint",
        type=Path,
        required=True,
    )

    parser.add_argument(
        "--output",
        type=Path,
        required=True,
    )

    parser.add_argument(
        "--dataset-kind",
        choices=("live", "simulation", "unspecified"),
        default="unspecified",
    )

    args = parser.parse_args()

    report = write_reports(
        args.checkpoint,
        args.output,
        dataset_kind=args.dataset_kind,
    )

    print(json.dumps({
        "model": report["model"],
        "progress": report["progress"],
        "answers": report["answers"],
        "performance": report["performance"],
        "output": str(args.output.resolve()),
    }, indent=2))


if __name__ == "__main__":
    main()
