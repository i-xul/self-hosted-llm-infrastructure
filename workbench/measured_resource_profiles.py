"""Build conservative resource profile candidates from calibration evidence."""

import math
import statistics

from workbench.calibration_registry import (
    read_registry,
    validate_evidence,
)

from workbench.model_resource_estimator import verify_metadata


PROFILE_VERSION = "1.0.0"

MINIMUM_RUNS = 3
MINIMUM_ACTIVE_SAMPLES = 3

RAM_SPREAD_LIMIT_GIB = 1.0
VRAM_SPREAD_LIMIT_GIB = 0.75

SAFETY_MULTIPLIER = 1.25
ROUNDING_STEP_GIB = 0.25

RAM_RESERVE_GIB = 3.0
VRAM_RESERVE_GIB = 1.5
PARTIAL_GPU_RESERVE_GIB = 0.5


def round_up(value):
    """Round upwards to the configured resource allocation step."""

    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value < 0
    ):
        raise ValueError("Invalid resource measurement.")

    return (
        math.ceil(value / ROUNDING_STEP_GIB)
        * ROUNDING_STEP_GIB
    )


def summarize(values):
    for value in values:
        round_up(value)

    return {
        "minimum_gib": min(values),
        "maximum_gib": max(values),
        "mean_gib": statistics.mean(values),
        "spread_gib": max(values) - min(values),
    }


def protocol_identity(result):
    return (
        result["calibration_version"],
        result.get("calibration_mode", "existing_profile"),
        result["context"],
        result["generation_limit"],
        result.get("retention_seconds"),
        result.get("retention_wait_seconds"),
        result["sampling_interval_seconds"],
    )


def hardware_identity(sample):
    name = sample.get("gpu_name")
    capacity = sample.get("gpu_capacity_gib")

    if not isinstance(name, str) or not name:
        raise ValueError("Missing GPU identity.")

    round_up(capacity)

    if capacity <= 0:
        raise ValueError("Invalid GPU capacity.")

    return name, capacity


def build_profile_candidate(
    metadata,
    records,
    model,
    *,
    context=4096,
):
    """Build an evidence-backed candidate, without authorizing inference."""

    models = verify_metadata(metadata)

    matches = [
        item for item in models
        if item["name"] == model
    ]

    if len(matches) != 1:
        raise ValueError("Model missing from metadata.")

    fixture = matches[0]

    candidate = {
        "profile_version": PROFILE_VERSION,
        "model": model,
        "digest": fixture["digest"],
        "ollama_version": metadata["ollama_version"],
        "metadata_sha256": metadata["metadata_sha256"],
        "context": context,
        "status": "insufficient_evidence",
        "production_admitted": False,
        "admission_granted": False,
        "generation_requests": 0,
        "cloud_api_requests": 0,
        "completed_runs": 0,
        "incomplete_runs": 0,
        "eligible_runs": 0,
        "evidence_run_ids": [],
        "reasons": [],
    }

    completed = []
    seen = set()

    for record in records:
        if record["model"] != model:
            continue

        if record["context"] != context:
            continue

        result = record["result"]

        if (
            result["model_identity"]["digest"] != fixture["digest"]
            or result["model_identity"]["ollama_version"]
            != metadata["ollama_version"]
            or result["metadata_sha256"]
            != metadata["metadata_sha256"]
        ):
            continue

        evidence = validate_evidence(result, metadata)

        if evidence["run_id"] != record["run_id"]:
            raise ValueError("Calibration evidence identity mismatch.")

        if evidence["run_id"] in seen:
            continue

        seen.add(evidence["run_id"])

        if result["status"] != "measurement_completed":
            candidate["incomplete_runs"] += 1
            continue

        candidate["completed_runs"] += 1

        metrics = result["measurements"]

        if metrics["active_model_samples"] < MINIMUM_ACTIVE_SAMPLES:
            continue

        if result["generation_limit"] != 64:
            continue

        completed.append((evidence, result))

    candidate["eligible_runs"] = len(completed)

    candidate["evidence_run_ids"] = sorted(
        evidence["run_id"]
        for evidence, result in completed
    )

    if len(completed) < MINIMUM_RUNS:
        candidate["reasons"].append(
            "At least three eligible completed calibrations required."
        )
        return candidate

    protocols = {
        protocol_identity(result)
        for evidence, result in completed
    }

    if len(protocols) != 1:
        candidate["status"] = "review_required"
        candidate["reasons"].append(
            "Calibration protocols differ."
        )
        return candidate

    hardware = {
        hardware_identity(sample)
        for evidence, result in completed
        for sample in result["samples"]
    }

    if len(hardware) != 1:
        candidate["status"] = "review_required"
        candidate["reasons"].append(
            "GPU identities or capacities differ."
        )
        return candidate

    gpu_name, gpu_capacity = next(iter(hardware))

    ram = summarize([
        result["measurements"][
            "observed_ram_consumption_delta_gib"
        ]
        for evidence, result in completed
    ])

    vram = summarize([
        result["measurements"][
            "observed_gpu_consumption_delta_gib"
        ]
        for evidence, result in completed
    ])

    candidate["ram_statistics"] = ram
    candidate["vram_statistics"] = vram

    if ram["spread_gib"] > RAM_SPREAD_LIMIT_GIB:
        candidate["reasons"].append(
            "RAM repeatability threshold exceeded."
        )

    if vram["spread_gib"] > VRAM_SPREAD_LIMIT_GIB:
        candidate["reasons"].append(
            "VRAM repeatability threshold exceeded."
        )

    if candidate["reasons"]:
        candidate["status"] = "review_required"
        return candidate

    partial = any(
        result["measurements"]["partial_gpu_counter_coverage"]
        for evidence, result in completed
    )

    ram_profile = round_up(
        ram["maximum_gib"] * SAFETY_MULTIPLIER
    )

    vram_profile = round_up(
        vram["maximum_gib"] * SAFETY_MULTIPLIER
    )

    if partial:
        vram_profile += PARTIAL_GPU_RESERVE_GIB

    candidate.update({
        "status": "profile_candidate",
        "gpu_name": gpu_name,
        "gpu_capacity_gib": gpu_capacity,
        "calibration_protocol": list(next(iter(protocols))),
        "generation_limit": 64,
        "partial_gpu_counter_coverage": partial,
        "estimated_ram_gib": ram_profile,
        "estimated_vram_gib": vram_profile,
        "required_free_ram_gib": ram_profile + RAM_RESERVE_GIB,
        "required_free_vram_gib": vram_profile + VRAM_RESERVE_GIB,
        "safety_multiplier": SAFETY_MULTIPLIER,
        "rounding_step_gib": ROUNDING_STEP_GIB,
        "ram_reserve_gib": RAM_RESERVE_GIB,
        "vram_reserve_gib": VRAM_RESERVE_GIB,
        "partial_gpu_reserve_gib": (
            PARTIAL_GPU_RESERVE_GIB if partial else 0.0
        ),
        "qualification": "diagnostic_workload_only",
        "limitations": [
            "Whole-system memory measurements.",
            "Observed peaks may miss short allocation spikes.",
            "No validated longer-context extrapolation.",
            "Hardware fingerprint is limited to GPU name and capacity.",
            "Production admission requires separate validation.",
        ],
    })

    return candidate


def build_profile_report(metadata, registry, *, context=4096):
    records = read_registry(registry)
    models = verify_metadata(metadata)

    profiles = [
        build_profile_candidate(
            metadata,
            records,
            model["name"],
            context=context,
        )
        for model in models
    ]

    return {
        "profile_version": PROFILE_VERSION,
        "metadata_sha256": metadata["metadata_sha256"],
        "context": context,
        "model_count": len(profiles),
        "candidate_count": sum(
            item["status"] == "profile_candidate"
            for item in profiles
        ),
        "production_profiles_admitted": 0,
        "generation_requests": 0,
        "cloud_api_requests": 0,
        "profiles": profiles,
    }
