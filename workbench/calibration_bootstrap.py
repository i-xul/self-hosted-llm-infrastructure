"""Bounded local generation for initial model calibration."""

import http.client
import json
import time

from workbench.calibration_admission import (
    CALIBRATION_CONTEXT,
    CALIBRATION_GENERATION_LIMIT,
    evaluate_calibration_admission,
)

from workbench.model_metadata import collect_metadata
from workbench.model_resource_estimator import verify_metadata


RETENTION_SECONDS = 20
RETENTION_WAIT_SECONDS = 25

PROMPT = (
    "Reply with exactly this text and nothing else: "
    "RESOURCE_CALIBRATION_OK"
)


def request_local_generation(payload):
    """Send one request to the fixed local Ollama endpoint."""

    connection = http.client.HTTPConnection(
        "127.0.0.1",
        11434,
        timeout=600,
    )

    try:
        connection.request(
            "POST",
            "/api/generate",
            body=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )

        response = connection.getresponse()

        if response.status != 200:
            raise RuntimeError(
                f"Local generation HTTP status: {response.status}"
            )

        limit = 1024 * 1024
        raw = response.read(limit + 1)

        if len(raw) > limit:
            raise RuntimeError("Unexpected response size.")

        result = json.loads(raw)

        if not isinstance(result, dict):
            raise RuntimeError("Invalid local generation response.")

        if result.get("model") != payload["model"]:
            raise RuntimeError("Unexpected response model.")

        if result.get("error"):
            raise RuntimeError(str(result["error"]))

        if result.get("done") is not True:
            raise RuntimeError("Incomplete local API response.")

        return result

    finally:
        connection.close()


def generate_initial_calibration(
    metadata,
    model,
    *,
    snapshot_reader,
    measured_registry=None,
):
    """Revalidate metadata and resources before bounded inference."""

    expected_models = [
        item for item in verify_metadata(metadata)
        if item["name"] == model
    ]

    if len(expected_models) != 1:
        raise ValueError("Invalid calibration model selection.")

    fresh = collect_metadata(models=[model])
    fresh_models = verify_metadata(fresh)

    if (
        fresh["ollama_version"] != metadata["ollama_version"]
        or fresh_models != expected_models
    ):
        raise RuntimeError("Model metadata changed before generation.")

    fixture = fresh_models[0]

    identity = {
        "model": model,
        "digest": fixture["digest"],
        "ollama_version": fresh["ollama_version"],
    }

    snapshot = snapshot_reader()

    decision = evaluate_calibration_admission(
        metadata,
        model,
        snapshot,
        identity,
    )

    if not decision["admitted"]:
        raise RuntimeError(
            "Final calibration admission blocked: "
            + "; ".join(decision["reasons"])
        )

    if measured_registry is not None:
        from workbench.calibration_registry import read_registry

        from workbench.measured_profile_admission import (
            evaluate_measured_admission,
        )

        measured_decision = evaluate_measured_admission(
            metadata,
            read_registry(measured_registry),
            model,
            snapshot_reader(),
            identity,
            context=CALIBRATION_CONTEXT,
            generation_limit=CALIBRATION_GENERATION_LIMIT,
        )

        if (
            measured_decision["status"] != "diagnostic_candidate"
            or measured_decision["would_admit_diagnostic"] is not True
        ):
            raise RuntimeError(
                "Final measured-profile admission blocked."
            )

    payload = {
        "model": model,
        "prompt": PROMPT,
        "stream": False,
        "keep_alive": f"{RETENTION_SECONDS}s",
        "options": {
            "temperature": 0,
            "seed": 42,
            "num_ctx": CALIBRATION_CONTEXT,
            "num_predict": CALIBRATION_GENERATION_LIMIT,
        },
    }

    if "thinking" in fixture["capabilities"]:
        payload["think"] = False

    try:
        return request_local_generation(payload)

    finally:
        time.sleep(RETENTION_WAIT_SECONDS)
