"""Persistent calibration evidence registry."""

import argparse
import hashlib
import json
import sqlite3

from contextlib import closing
from pathlib import Path

from workbench.model_calibration import summarize_measurements
from workbench.model_resource_estimator import verify_metadata


REGISTRY_VERSION = "1.0.0"

VALID_STATUSES = {
    "blocked",
    "generation_failed",
    "insufficient_measurements",
    "competing_models_detected",
    "model_identity_changed",
    "model_still_loaded",
    "unexpected_response",
    "measurement_completed",
}


def canonical_json(value):
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )


def content_digest(value):
    return hashlib.sha256(
        canonical_json(value).encode("utf-8")
    ).hexdigest()


def validate_evidence(result, metadata):
    """Validate identity and recorded resource measurements."""

    models = verify_metadata(metadata)

    model = result["model"]
    identity = result["model_identity"]
    context = result["context"]
    status = result["status"]

    if status not in VALID_STATUSES:
        raise ValueError("Unknown calibration status.")

    if type(context) is not int or context <= 0:
        raise ValueError("Invalid calibration context.")

    matches = [
        item for item in models
        if item["name"] == model
    ]

    if len(matches) != 1:
        raise ValueError("Calibration model missing from metadata.")

    fixture = matches[0]

    if (
        identity["model"] != model
        or identity["digest"] != fixture["digest"]
        or identity["ollama_version"]
        != metadata["ollama_version"]
    ):
        raise ValueError("Calibration model identity mismatch.")

    if (
        result["metadata_sha256"]
        != metadata["metadata_sha256"]
    ):
        raise ValueError("Calibration metadata identity mismatch.")

    maximum = fixture.get("context_length")

    if maximum is not None and context > maximum:
        raise ValueError("Calibration context exceeds model limit.")

    if result.get("eligible_for_profile_update") is not False:
        raise ValueError("Unexpected profile promotion state.")

    if result.get("cloud_api_requests") != 0:
        raise ValueError("Unexpected cloud API usage.")

    samples = result.get("samples")

    if samples:
        recalculated = summarize_measurements(
            samples,
            model,
        )

        if recalculated != result.get("measurements"):
            raise ValueError("Resource measurement summary mismatch.")

    if status == "measurement_completed":
        metrics = result.get("measurements") or {}

        if (
            not samples
            or metrics.get("active_model_samples", 0) <= 0
            or metrics.get("competing_models")
            or result.get("response_correct") is not True
            or result.get("model_identity_unchanged") is not True
            or result.get("model_unloaded") is not True
            or result.get("sampling_errors")
            or result.get("cleanup_error")
            or result.get("error")
        ):
            raise ValueError(
                "Completed calibration lacks required evidence."
            )

        evidence_status = "observed_only"

    else:
        evidence_status = "incomplete"

    return {
        "run_id": content_digest(result),
        "model": model,
        "digest": identity["digest"],
        "ollama_version": identity["ollama_version"],
        "context": context,
        "calibration_version": result["calibration_version"],
        "status": status,
        "evidence_status": evidence_status,
        "profile_admitted": False,
        "result": result,
    }


def initialize(database):
    database.execute("""
        CREATE TABLE IF NOT EXISTS registry_metadata (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            version TEXT NOT NULL
        )
    """)

    database.execute(
        "INSERT OR IGNORE INTO registry_metadata VALUES (1, ?)",
        (REGISTRY_VERSION,),
    )

    version = database.execute(
        "SELECT version FROM registry_metadata WHERE id = 1"
    ).fetchone()[0]

    if version != REGISTRY_VERSION:
        raise RuntimeError("Unsupported registry version.")

    database.execute("""
        CREATE TABLE IF NOT EXISTS calibrations (
            run_id TEXT PRIMARY KEY,
            model TEXT NOT NULL,
            digest TEXT NOT NULL,
            ollama_version TEXT NOT NULL,
            context INTEGER NOT NULL,
            calibration_version TEXT NOT NULL,
            status TEXT NOT NULL,
            evidence_status TEXT NOT NULL,
            result_json TEXT NOT NULL
        )
    """)


def register_calibrations(path, results, metadata):
    """Validate and append calibration evidence atomically."""

    entries = [
        validate_evidence(result, metadata)
        for result in results
    ]

    if not entries:
        raise ValueError("No calibration records supplied.")

    path = Path(path)

    path.parent.mkdir(parents=True, exist_ok=True)

    inserted = 0
    duplicates = 0

    with closing(sqlite3.connect(path, timeout=30)) as database:

        database.execute("PRAGMA synchronous=FULL")
        database.execute("BEGIN IMMEDIATE")

        try:
            initialize(database)

            for entry in entries:
                encoded = canonical_json(entry["result"])

                existing = database.execute(
                    "SELECT result_json FROM calibrations "
                    "WHERE run_id = ?",
                    (entry["run_id"],),
                ).fetchone()

                if existing is not None:
                    if existing[0] != encoded:
                        raise RuntimeError(
                            "Stored calibration integrity mismatch."
                        )

                    duplicates += 1
                    continue

                database.execute("""
                    INSERT INTO calibrations VALUES (
                        ?, ?, ?, ?, ?, ?, ?, ?, ?
                    )
                """, (
                    entry["run_id"],
                    entry["model"],
                    entry["digest"],
                    entry["ollama_version"],
                    entry["context"],
                    entry["calibration_version"],
                    entry["status"],
                    entry["evidence_status"],
                    encoded,
                ))

                inserted += 1

            database.commit()

        except BaseException:
            database.rollback()
            raise

    return {
        "inserted": inserted,
        "duplicates": duplicates,
    }


def read_registry(path):
    """Read stored evidence without modifying the registry."""

    path = Path(path).resolve()

    if not path.is_file():
        raise FileNotFoundError(path)

    with closing(sqlite3.connect(
        path.as_uri() + "?mode=ro",
        uri=True,
        timeout=30,
    )) as database:

        database.row_factory = sqlite3.Row

        rows = database.execute("""
            SELECT *
            FROM calibrations
            ORDER BY model, context, rowid
        """).fetchall()

    records = []

    for row in rows:
        record = dict(row)

        result = json.loads(
            record.pop("result_json")
        )

        if content_digest(result) != record["run_id"]:
            raise RuntimeError("Calibration evidence corrupted.")

        record["result"] = result
        record["profile_admitted"] = False

        records.append(record)

    return records


def registry_summary(path):
    records = read_registry(path)

    return {
        "registry_version": REGISTRY_VERSION,
        "calibration_count": len(records),
        "model_count": len({
            item["digest"] for item in records
        }),
        "completed_measurements": sum(
            item["status"] == "measurement_completed"
            for item in records
        ),
        "incomplete_measurements": sum(
            item["status"] != "measurement_completed"
            for item in records
        ),
        "admitted_profiles": 0,
        "records": [
            {
                **{
                    key: value
                    for key, value in item.items()
                    if key != "result"
                },
                "measurements": item["result"].get(
                    "measurements"
                ),
            }
            for item in records
        ],
    }


def main():
    parser = argparse.ArgumentParser(
        description="Register local model calibration evidence."
    )

    parser.add_argument(
        "--registry",
        type=Path,
        required=True,
    )

    parser.add_argument(
        "--metadata",
        type=Path,
    )

    parser.add_argument(
        "--import-result",
        type=Path,
        action="append",
    )

    args = parser.parse_args()

    imported = None

    if args.import_result:
        if args.metadata is None:
            parser.error("--metadata required when importing.")

        metadata = json.loads(
            args.metadata.read_text(encoding="utf-8")
        )

        results = [
            json.loads(
                path.read_text(encoding="utf-8")
            )
            for path in args.import_result
        ]

        imported = register_calibrations(
            args.registry,
            results,
            metadata,
        )

    print(json.dumps({
        "import": imported,
        **registry_summary(args.registry),
        "cloud_api_requests": 0,
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
