"""Controlled local inference resource calibration."""

import argparse
import json
import threading
import time

from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from workbench.evaluation_engine import local_identity

from workbench.calibration_admission import (
    evaluate_calibration_admission,
)

from workbench.calibration_bootstrap import (
    generate_initial_calibration,
)

from workbench.model_resource_estimator import verify_metadata

from workbench.resource_admission import (
    MODEL_ESTIMATES,
    evaluate_admission,
    generate_guarded_profile_local,
    read_snapshot,
)


CALIBRATION_VERSION = "1.2.0"

CALIBRATION_CONTEXTS = (4096, 8192, 12288)

CALIBRATION_TOKENS = 64
RETENTION_SECONDS = 20
RETENTION_WAIT_SECONDS = 25

CALIBRATION_PROMPT = (
    "Reply with exactly this text and nothing else: "
    "RESOURCE_CALIBRATION_OK"
)


def snapshot_record(snapshot):
    return asdict(snapshot)


def summarize_measurements(samples, model):
    """Summarize observed memory usage, not theoretical peaks."""

    if not samples:
        raise ValueError("No resource samples available.")

    baseline = samples[0]

    ram_values = [
        item["free_ram_gib"]
        for item in samples
    ]

    gpu_values = [
        item["dedicated_gpu_used_gib"]
        for item in samples
    ]

    active_samples = [
        item for item in samples
        if model in item.get("active_models", ())
    ]

    competing_models = sorted({
        active
        for item in samples
        for active in item.get("active_models", ())
        if active != model
    })

    return {
        "sample_count": len(samples),
        "active_model_samples": len(active_samples),
        "baseline_free_ram_gib": baseline["free_ram_gib"],
        "minimum_free_ram_gib": min(ram_values),
        "observed_ram_consumption_delta_gib": max(
            0,
            baseline["free_ram_gib"] - min(ram_values),
        ),
        "baseline_gpu_used_gib": baseline[
            "dedicated_gpu_used_gib"
        ],
        "observed_peak_gpu_used_gib": max(gpu_values),
        "observed_gpu_consumption_delta_gib": max(
            0,
            max(gpu_values)
            - baseline["dedicated_gpu_used_gib"],
        ),
        "gpu_capacity_gib": baseline["gpu_capacity_gib"],
        "partial_gpu_counter_coverage": any(
            item.get("missing_gpu_identities")
            for item in samples
        ),
        "competing_models": competing_models,
    }


def run_sampled(operation, snapshot_reader, interval):
    """Sample resources while a local operation runs."""

    if interval <= 0:
        raise ValueError("Sampling interval must be positive.")

    stop = threading.Event()

    samples = []
    errors = []

    started = time.monotonic()

    def sampler():
        while not stop.is_set():
            try:
                record = snapshot_record(snapshot_reader())

                record["elapsed_seconds"] = round(
                    time.monotonic() - started,
                    3,
                )

                samples.append(record)

            except Exception as error:
                errors.append(str(error))
                break

            stop.wait(interval)

    worker = threading.Thread(
        target=sampler,
        name="calibration-resource-monitor",
    )

    worker.start()

    response = None
    execution_error = None

    try:
        response = operation()

    except Exception as error:
        execution_error = str(error)

    finally:
        stop.set()
        worker.join()

    return {
        "response": response,
        "error": execution_error,
        "samples": samples,
        "sampling_errors": errors,
    }



def generate_retained_calibration(
    model,
    prompt,
    *,
    num_ctx,
    num_predict,
):
    """Retain the model briefly for active resource sampling."""

    response = generate_guarded_profile_local(
        model,
        prompt,
        num_ctx=num_ctx,
        num_predict=num_predict,
        keep_alive=f"{RETENTION_SECONDS}s",
    )

    time.sleep(RETENTION_WAIT_SECONDS)

    return response


def run_calibration(
    metadata,
    model,
    context,
    *,
    interval=2.0,
    bootstrap=False,
    measured_registry=None,
    identity_reader=None,
    snapshot_reader=None,
    generator=None,
    admission=None,
    monitor=None,
):
    """Calibrate an explicitly supported local model."""

    if measured_registry is not None and not bootstrap:
        raise ValueError(
            "Measured diagnostic routing requires bootstrap mode."
        )

    if bootstrap:
        if model in MODEL_ESTIMATES:
            raise ValueError(
                "Use the existing calibrated-model pathway."
            )

        if context != 4096:
            raise ValueError(
                "Bootstrap calibration requires context 4096."
            )

        if generator is not None or admission is not None:
            raise ValueError(
                "Bootstrap safety policy cannot be overridden."
            )

    elif model not in MODEL_ESTIMATES:
        raise ValueError(
            "Model has no existing safety profile. "
            "Explicit bootstrap authorization is required."
        )

    if context not in CALIBRATION_CONTEXTS:
        raise ValueError("Unsupported calibration context.")

    if interval <= 0:
        raise ValueError("Invalid sampling interval.")

    identity_reader = identity_reader or local_identity
    snapshot_reader = snapshot_reader or read_snapshot
    generator = generator or generate_retained_calibration
    admission = admission or evaluate_admission
    monitor = monitor or run_sampled

    models = verify_metadata(metadata)

    matches = [
        item for item in models
        if item["name"] == model
    ]

    if len(matches) != 1:
        raise ValueError("Model missing from metadata.")

    fixture = matches[0]

    if (
        fixture.get("context_length") is not None
        and context > fixture["context_length"]
    ):
        raise ValueError("Context exceeds model limit.")

    identity = identity_reader(model)

    if (
        identity["digest"] != fixture["digest"]
        or identity["ollama_version"]
        != metadata["ollama_version"]
    ):
        raise RuntimeError(
            "Model or Ollama identity has changed."
        )

    baseline = snapshot_reader()

    if bootstrap:
        decision = evaluate_calibration_admission(
            metadata,
            model,
            baseline,
            identity,
            context=context,
            generation_limit=CALIBRATION_TOKENS,
        )
    else:
        decision = admission(
            model,
            baseline,
            num_ctx=context,
        )

    result = {
        "calibration_version": CALIBRATION_VERSION,
        "measured_routing_requested": measured_registry is not None,
        "calibration_mode": (
            "bootstrap" if bootstrap else "existing_profile"
        ),
        "timestamp": datetime.now(
            timezone.utc
        ).isoformat(),
        "model": model,
        "model_identity": identity,
        "metadata_sha256": metadata["metadata_sha256"],
        "context": context,
        "generation_limit": CALIBRATION_TOKENS,
        "retention_seconds": RETENTION_SECONDS,
        "retention_wait_seconds": RETENTION_WAIT_SECONDS,
        "sampling_interval_seconds": interval,
        "admission": decision,
        "baseline": snapshot_record(baseline),
        "status": "blocked",
        "generation_attempts": 0,
        "cloud_api_requests": 0,
        "eligible_for_profile_update": False,
    }

    if not decision["admitted"]:
        return result

    def operation():
        if bootstrap and measured_registry is not None:
            return generate_initial_calibration(
                metadata,
                model,
                snapshot_reader=snapshot_reader,
                measured_registry=measured_registry,
            )

        if bootstrap:
            return generate_initial_calibration(
                metadata,
                model,
                snapshot_reader=snapshot_reader,
            )

        return generator(
            model,
            CALIBRATION_PROMPT,
            num_ctx=context,
            num_predict=CALIBRATION_TOKENS,
        )

    started = time.monotonic()

    execution = monitor(
        operation,
        snapshot_reader,
        interval,
    )

    samples = [
        snapshot_record(baseline),
        *execution["samples"],
    ]

    cleanup_error = None

    try:
        final = snapshot_record(snapshot_reader())
        samples.append(final)

    except Exception as error:
        final = None
        cleanup_error = str(error)

    measurements = summarize_measurements(
        samples,
        model,
    )

    response = execution["response"] or {}

    response_correct = (
        response.get("response", "").strip()
        == "RESOURCE_CALIBRATION_OK"
        and response.get("done") is True
        and response.get("done_reason") == "stop"
    )

    identity_unchanged = (
        identity_reader(model) == identity
    )

    model_unloaded = (
        final is not None
        and not final["active_models"]
    )

    if execution["error"] is not None:
        status = "generation_failed"

    elif (
        execution["sampling_errors"]
        or cleanup_error
        or measurements["active_model_samples"] == 0
    ):
        status = "insufficient_measurements"

    elif measurements["competing_models"]:
        status = "competing_models_detected"

    elif not identity_unchanged:
        status = "model_identity_changed"

    elif not model_unloaded:
        status = "model_still_loaded"

    elif not response_correct:
        status = "unexpected_response"

    else:
        status = "measurement_completed"

    result.update({
        "status": status,
        "generation_attempts": 1,
        "duration_seconds": round(
            time.monotonic() - started,
            3,
        ),
        "response_correct": response_correct,
        "model_identity_unchanged": identity_unchanged,
        "model_unloaded": model_unloaded,
        "response": response,
        "error": execution["error"],
        "sampling_errors": execution["sampling_errors"],
        "cleanup_error": cleanup_error,
        "measurements": measurements,
        "samples": samples,
        "limitations": [
            "Measurements include whole-system memory usage.",
            "Observed peaks are limited by the sampling interval.",
            "Short calibration prompts do not represent all workloads.",
            "Partial GPU counter coverage is explicitly recorded.",
            "Automatic profile promotion is not implemented.",
        ],
    })

    return result


def main():
    parser = argparse.ArgumentParser(
        description="Controlled local model resource calibration."
    )

    parser.add_argument("--model", required=True)

    parser.add_argument(
        "--metadata",
        required=True,
        type=Path,
    )

    parser.add_argument(
        "--context",
        type=int,
        choices=CALIBRATION_CONTEXTS,
        default=4096,
    )

    parser.add_argument(
        "--output",
        required=True,
        type=Path,
    )

    parser.add_argument(
        "--run",
        action="store_true",
        required=True,
        help="Explicitly authorize one real calibration attempt.",
    )

    parser.add_argument(
        "--bootstrap",
        action="store_true",
        help="Authorize bounded initial calibration of a new model.",
    )

    args = parser.parse_args()

    if args.output.exists():
        raise FileExistsError(args.output)

    metadata = json.loads(
        args.metadata.read_text(encoding="utf-8")
    )

    result = run_calibration(
        metadata,
        args.model,
        args.context,
        bootstrap=args.bootstrap,
    )

    args.output.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with args.output.open("x", encoding="utf-8") as file:
        json.dump(
            result,
            file,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )

        file.write(chr(10))

    print(json.dumps({
        "model": result["model"],
        "context": result["context"],
        "status": result["status"],
        "measurements": result.get("measurements"),
        "output": str(args.output.resolve()),
        "cloud_api_requests": 0,
    }, indent=2))


if __name__ == "__main__":
    main()
