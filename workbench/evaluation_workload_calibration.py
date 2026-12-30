"""Measure resources under a bounded benchmark-sized workload."""

import time

from dataclasses import asdict

from workbench.calibration_bootstrap import request_local_generation
from workbench.evaluation_engine import NUM_CTX, NUM_PREDICT
from workbench.evaluation_onboarding import plan_model_onboarding
from workbench.model_calibration import (
    run_sampled,
    summarize_measurements,
)
from workbench.model_metadata import collect_metadata
from workbench.model_resource_estimator import verify_metadata
from workbench.resource_admission import read_snapshot


VERSION = "1.1.0"

MIN_PROMPT_TOKENS = 3000
MIN_GENERATED_TOKENS = 2048
MIN_ACTIVE_SAMPLES = 2

RETENTION_SECONDS = 20
RETENTION_WAIT_SECONDS = 25

MIN_FREE_RAM_GIB = 3.0
MIN_FREE_VRAM_GIB = 1.5


def build_payload(fixture, *, thinking=False):
    """Build a substantial structured-data transformation task."""
    if type(thinking) is not bool:
        raise ValueError("Invalid thinking mode.")
    if thinking and "thinking" not in (fixture.get("capabilities") or []):
        raise ValueError("Thinking capability unavailable.")

    services = (
        "web", "database", "backup", "monitoring",
        "network", "storage", "logging", "cache",
        "authentication",
    )

    statuses = ("healthy", "degraded", "offline")

    records = []

    for index in range(1, 181):
        service = services[(index - 1) % len(services)]
        status = statuses[(index - 1) % len(statuses)]

        records.append(
            f"{index:03d}|node-{index:03d}|{service}|"
            f"{status}|{20 + index % 70}|"
            f"{100 + index * 3}|{index % 12}"
        )

    instructions = (
        "Convert every input record into a separate JSON object. "
        "Use these exact field names: record_id, hostname, "
        "service_name, service_status, cpu_usage_percent, "
        "memory_usage_megabytes, error_count. "
        "Preserve the original values and record order. "
        "Write one complete JSON object per line. "
        "Do not summarize, abbreviate, skip records, or use "
        "ellipsis. Do not write Python code or explanations. "
        "Process all records starting from record 001."
    )

    prompt = (
        instructions + chr(10) + chr(10)
        + "INPUT RECORDS:" + chr(10)
        + chr(10).join(records)
        + chr(10) + chr(10)
        + "OUTPUT JSON OBJECTS:" + chr(10)
    )

    payload = {
        "model": fixture["name"],
        "prompt": prompt,
        "stream": False,
        "keep_alive": f"{RETENTION_SECONDS}s",
        "options": {
            "temperature": 0,
            "seed": 42,
            "num_ctx": NUM_CTX,
            "num_predict": NUM_PREDICT,
        },
    }

    if "thinking" in fixture["capabilities"]:
        payload["think"] = thinking

    return payload


def assess_measurement(response, measurements):
    """Reject incomplete or insufficient workload evidence."""

    reasons = []

    for field, minimum in (
        ("prompt_eval_count", MIN_PROMPT_TOKENS),
        ("eval_count", MIN_GENERATED_TOKENS),
    ):
        count = response.get(field)

        if type(count) is not int or count < minimum:
            reasons.append(f"Insufficient workload: {field}")

    generated = response.get("eval_count")

    if type(generated) is int and generated > NUM_PREDICT:
        reasons.append("Generation exceeded requested budget.")

    if response.get("done") is not True:
        reasons.append("Incomplete API response.")

    if response.get("done_reason") != "length":
        reasons.append("Full generation budget was not exhausted.")

    prompt_tokens = response.get("prompt_eval_count")

    if (
        type(prompt_tokens) is int
        and type(generated) is int
        and prompt_tokens + generated > NUM_CTX
    ):
        reasons.append("Workload exceeded configured context.")

    if measurements["active_model_samples"] < MIN_ACTIVE_SAMPLES:
        reasons.append("Insufficient active model samples.")

    if measurements["competing_models"]:
        reasons.append("Competing models detected.")

    if measurements["minimum_free_ram_gib"] < MIN_FREE_RAM_GIB:
        reasons.append("Observed RAM headroom too low.")

    reserve = MIN_FREE_VRAM_GIB

    if measurements["partial_gpu_counter_coverage"]:
        reserve += 0.5

    free_vram = (
        measurements["gpu_capacity_gib"]
        - measurements["observed_peak_gpu_used_gib"]
    )

    if free_vram < reserve:
        reasons.append("Observed VRAM headroom too low.")

    return reasons


def calibration_admission(metadata, model, snapshot, thinking):
    decision = plan_model_onboarding(metadata, model, snapshot)
    # An existing model can be measured in thinking mode only under
    # its normal, non-spill resource admission. Sampling still applies.
    if thinking and decision["existing_profile"]:
        if (
            decision["status"] == "existing_profile_ready"
            and decision["existing_decision"]["admission_mode"] == "normal"
        ):
            decision = {
                **decision,
                "candidate_for_calibration": True,
                "status": "workload_calibration_candidate",
            }
    return decision


def run_workload_calibration(model, *, thinking=False):
    """Perform one explicitly selected local workload calibration."""

    metadata = collect_metadata(models=[model])
    fixture = verify_metadata(metadata)[0]

    if type(thinking) is not bool:
        raise ValueError("Invalid thinking mode.")
    if thinking and fixture.get("supports_thinking") is not True:
        raise ValueError("Thinking capability unavailable.")

    baseline = read_snapshot()

    decision = calibration_admission(metadata, model, baseline, thinking)

    result = {
        "version": VERSION,
        "model": model,
        "model_identity": decision["model_identity"],
        "context": NUM_CTX,
        "generation_limit": NUM_PREDICT,
        "admission": decision,
        "baseline": asdict(baseline),
        "status": "blocked",
        "generation_attempts": 0,
        "production_authorized": False,
        "eligible_for_profile_review": False,
        "cloud_api_requests": 0,
    }

    if thinking:
        result["thinking"] = True

    if not decision["candidate_for_calibration"]:
        return result

    def operation():
        fresh = collect_metadata(models=[model])

        if (
            verify_metadata(fresh) != [fixture]
            or fresh["ollama_version"] != metadata["ollama_version"]
        ):
            raise RuntimeError("Model identity changed.")

        latest = calibration_admission(fresh, model, read_snapshot(), thinking)

        if not latest["candidate_for_calibration"]:
            raise RuntimeError("Final workload admission blocked.")

        result["generation_attempts"] += 1

        try:
            return request_local_generation(
                build_payload(fixture, **({"thinking": True} if thinking else {}))
            )
        finally:
            time.sleep(RETENTION_WAIT_SECONDS)

    started = time.monotonic()

    execution = run_sampled(
        operation,
        read_snapshot,
        2.0,
    )

    samples = [
        asdict(baseline),
        *execution["samples"],
    ]

    reasons = []

    if execution["error"]:
        reasons.append(execution["error"])

    reasons.extend(execution["sampling_errors"])

    try:
        final = read_snapshot()
        samples.append(asdict(final))

        if final.active_models:
            reasons.append("Model unload not confirmed.")

    except Exception as error:
        reasons.append(f"Final resource check failed: {error}")

    if any(
        item["gpu_name"] != baseline.gpu_name
        or item["gpu_capacity_gib"] != baseline.gpu_capacity_gib
        for item in samples
    ):
        reasons.append("GPU identity changed during measurement.")

    try:
        fresh = collect_metadata(models=[model])

        if (
            verify_metadata(fresh) != [fixture]
            or fresh["ollama_version"] != metadata["ollama_version"]
        ):
            reasons.append("Post-generation identity mismatch.")

    except Exception as error:
        reasons.append(f"Final identity check failed: {error}")

    response = execution["response"] or {}

    measurements = summarize_measurements(
        samples,
        model,
    )

    reasons.extend(
        assess_measurement(response, measurements)
    )

    if thinking and not (
        isinstance(response.get("thinking"), str)
        and response["thinking"].strip()
    ):
        reasons.append("Thinking output not observed.")

    result.update({
        "status": (
            "measurement_completed"
            if not reasons
            else "measurement_rejected"
        ),
        "eligible_for_profile_review": not reasons,
        "duration_seconds": round(
            time.monotonic() - started, 3
        ),
        "response": response,
        "measurements": measurements,
        "samples": samples,
        "reasons": reasons,
    })

    return result
