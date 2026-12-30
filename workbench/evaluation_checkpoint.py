"""Persistent transactional model evaluation checkpoints."""

import hashlib
import json
import sqlite3

from contextlib import contextmanager
from pathlib import Path


def canonical_json(data):
    return json.dumps(
        data,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )


@contextmanager
def transaction(path):
    connection = sqlite3.connect(path, timeout=30)

    try:
        connection.execute("PRAGMA synchronous=FULL")
        connection.execute("BEGIN IMMEDIATE")

        yield connection

        connection.commit()

    except BaseException:
        connection.rollback()
        raise

    finally:
        connection.close()


def initialize_checkpoint(path, plan):
    path = Path(path)

    jobs = plan["jobs"]
    identifiers = [job["job_id"] for job in jobs]

    if not identifiers or len(identifiers) != len(set(identifiers)):
        raise ValueError("Invalid evaluation jobs.")

    encoded = canonical_json(plan)
    digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    path.parent.mkdir(parents=True, exist_ok=True)

    with transaction(path) as database:
        database.execute("""
            CREATE TABLE IF NOT EXISTS metadata (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                plan_sha256 TEXT NOT NULL,
                plan_json TEXT NOT NULL
            )
        """)

        database.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                job_id TEXT PRIMARY KEY,
                ordinal INTEGER UNIQUE NOT NULL,
                status TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                job_json TEXT NOT NULL,
                result_json TEXT
            )
        """)

        existing = database.execute(
            "SELECT plan_sha256, plan_json FROM metadata WHERE id = 1"
        ).fetchone()

        if existing is not None:
            if existing != (digest, encoded):
                raise RuntimeError("Checkpoint belongs to another plan.")

            stored = database.execute(
                "SELECT job_id, job_json FROM jobs ORDER BY ordinal"
            ).fetchall()

            expected = [
                (job["job_id"], canonical_json(job))
                for job in jobs
            ]

            if stored != expected:
                raise RuntimeError("Checkpoint job manifest mismatch.")

            return False

        database.execute(
            "INSERT INTO metadata VALUES (1, ?, ?)",
            (digest, encoded),
        )

        database.executemany(
            """
            INSERT INTO jobs (
                job_id, ordinal, status, job_json
            ) VALUES (?, ?, 'pending', ?)
            """,
            [
                (job["job_id"], index, canonical_json(job))
                for index, job in enumerate(jobs)
            ],
        )

    return True


def checkpoint_summary(path):
    if not Path(path).is_file():
        raise FileNotFoundError(path)

    with transaction(path) as database:
        counts = dict(
            database.execute(
                "SELECT status, COUNT(*) FROM jobs GROUP BY status"
            ).fetchall()
        )

    return {
        "total": sum(counts.values()),
        "pending": counts.get("pending", 0),
        "running": counts.get("running", 0),
        "completed": counts.get("completed", 0),
        "failed": counts.get("failed", 0),
        "skipped": counts.get("skipped", 0),
    }


def skip_unsupported_thinking_jobs(path, model_identity):
    """Mark only pending conditional thinking jobs using pinned capability evidence."""
    with transaction(path) as database:
        if database.execute(
            "SELECT COUNT(*) FROM jobs WHERE status = 'running'"
        ).fetchone()[0]:
            raise RuntimeError("An unfinished job exists.")
        plan = json.loads(database.execute(
            "SELECT plan_json FROM metadata WHERE id = 1"
        ).fetchone()[0])
        policy = plan["execution_settings"].get("thinking_policy", {})
        if (
            plan["model_identity"] != model_identity
            or policy.get("supports_thinking") is not False
        ):
            raise ValueError("Missing unsupported-thinking evidence.")

        count = 0
        for job in plan["jobs"]:
            if not (job["thinking"] and job["conditional"]):
                continue
            result = {
                "model": plan["model"],
                "model_identity": model_identity,
                "job": job,
                "skip_reason": "model_does_not_support_thinking",
                "supports_thinking": False,
            }
            cursor = database.execute(
                "UPDATE jobs SET status = 'skipped', result_json = ? "
                "WHERE job_id = ? AND status = 'pending'",
                (canonical_json(result), job["job_id"]),
            )
            count += cursor.rowcount
        return count


def claim_next_job(path, *, eligible_job_ids=None):
    """Claim one pending job for sequential evaluation."""

    with transaction(path) as database:
        running = database.execute(
            "SELECT COUNT(*) FROM jobs WHERE status = 'running'"
        ).fetchone()[0]

        if running:
            raise RuntimeError(
                "An unfinished job exists. "
                "Recover only after verifying the previous runner stopped."
            )

        query = (
            "SELECT job_id, job_json FROM jobs "
            "WHERE status = 'pending'"
        )
        parameters = ()

        if eligible_job_ids is not None:
            parameters = tuple(eligible_job_ids)

            if not parameters:
                return None

            placeholders = ",".join("?" for _ in parameters)
            query += f" AND job_id IN ({placeholders})"

        query += " ORDER BY ordinal LIMIT 1"

        row = database.execute(query, parameters).fetchone()

        if row is None:
            return None

        job_id, encoded = row

        database.execute("""
            UPDATE jobs
            SET status = 'running', attempts = attempts + 1
            WHERE job_id = ?
        """, (job_id,))

        return json.loads(encoded)


def finish_job(path, job_id, result, status="completed"):
    """Save result and final execution status in one transaction."""

    if status not in {"completed", "failed", "skipped"}:
        raise ValueError("Invalid final job status.")

    encoded = canonical_json(result)

    with transaction(path) as database:
        cursor = database.execute("""
            UPDATE jobs
            SET status = ?, result_json = ?
            WHERE job_id = ? AND status = 'running'
        """, (status, encoded, job_id))

        if cursor.rowcount != 1:
            raise RuntimeError("Job is not running.")


def recover_interrupted_jobs(path, *, confirmed_idle=False):
    """Restore unfinished jobs after confirmed runner termination."""

    if not confirmed_idle:
        raise RuntimeError(
            "Previous runner termination must be confirmed."
        )

    with transaction(path) as database:
        cursor = database.execute("""
            UPDATE jobs
            SET status = 'pending'
            WHERE status = 'running'
        """)

        return cursor.rowcount


def read_job_results(path):
    with transaction(path) as database:
        rows = database.execute("""
            SELECT job_id, status, attempts, result_json
            FROM jobs
            ORDER BY ordinal
        """).fetchall()

    return [
        {
            "job_id": job_id,
            "status": status,
            "attempts": attempts,
            "result": json.loads(result) if result else None,
        }
        for job_id, status, attempts, result in rows
    ]
