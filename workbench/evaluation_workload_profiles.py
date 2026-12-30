"""Persistent workload resource profile evidence registry."""

import hashlib
import json
import math

from pathlib import Path

from workbench.evaluation_engine import NUM_CTX, NUM_PREDICT
from workbench.evaluation_workload_calibration import (
    assess_measurement,
)
from workbench.model_calibration import summarize_measurements


REGISTRY_VERSION = "1.0.0"

RAM_MARGIN_GIB = 3.0
VRAM_MARGIN_GIB = 1.5
PARTIAL_COVERAGE_MARGIN_GIB = 0.5


def digest_json(value):
    canonical = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )

    return hashlib.sha256(
        canonical.encode("utf-8")
    ).hexdigest()


def valid_number(value):
    return (
        type(value) in (int, float)
        and math.isfinite(value)
        and value >= 0
    )


def build_profile(evidence, identity):
    """Validate measurements and derive a conservative profile."""

    if (
        evidence["version"] != "1.1.0"
        or evidence["status"] != "measurement_completed"
        or evidence["eligible_for_profile_review"] is not True
        or evidence["production_authorized"] is not False
        or evidence["generation_attempts"] != 1
        or evidence["cloud_api_requests"] != 0
        or evidence["context"] != NUM_CTX
        or evidence["generation_limit"] != NUM_PREDICT
        or evidence.get("reasons") != []
    ):
        raise ValueError("Unqualified workload evidence.")

    thinking = evidence.get("thinking", False)
    if type(thinking) is not bool:
        raise ValueError("Invalid calibration thinking mode.")

    model = evidence["model"]

    if (
        evidence["model_identity"] != identity
        or identity["model"] != model
    ):
        raise ValueError("Model identity mismatch.")

    samples = evidence["samples"]
    baseline = evidence["baseline"]

    if not samples or samples[0] != baseline:
        raise ValueError("Invalid baseline measurement.")

    if baseline["active_models"] or samples[-1]["active_models"]:
        raise ValueError("Idle baseline or final state missing.")

    for record in samples:
        for field in (
            "free_ram_gib",
            "dedicated_gpu_used_gib",
            "gpu_capacity_gib",
        ):
            if not valid_number(record[field]):
                raise ValueError("Invalid resource measurement.")

        if (
            record["gpu_capacity_gib"] <= 0
            or record["dedicated_gpu_used_gib"]
            > record["gpu_capacity_gib"]
            or record["gpu_name"] != baseline["gpu_name"]
            or record["gpu_capacity_gib"]
            != baseline["gpu_capacity_gib"]
        ):
            raise ValueError("Invalid GPU measurement or identity.")

    measured = summarize_measurements(samples, model)

    if measured != evidence["measurements"]:
        raise ValueError("Resource summary integrity mismatch.")

    response = evidence["response"]

    if response.get("model") != model:
        raise ValueError("Generation response model mismatch.")

    if thinking and not (
        isinstance(response.get("thinking"), str)
        and response["thinking"].strip()
    ):
        raise ValueError("Thinking output not observed.")

    reasons = assess_measurement(response, measured)

    if reasons:
        raise ValueError("; ".join(reasons))

    admission = evidence["admission"]

    if (
        admission["candidate_for_calibration"] is not True
        or admission["model_identity"] != identity
        or admission["context"] != NUM_CTX
        or admission["generation_limit"] != NUM_PREDICT
    ):
        raise ValueError("Invalid calibration admission evidence.")

    estimated_ram = admission["required_ram_gib"]
    estimated_vram = admission["required_vram_gib"]

    if not all(
        valid_number(value) and value > 0
        for value in (estimated_ram, estimated_vram)
    ):
        raise ValueError("Invalid admission thresholds.")

    measured_ram = (
        measured["observed_ram_consumption_delta_gib"]
        + RAM_MARGIN_GIB
    )

    measured_vram = (
        measured["observed_gpu_consumption_delta_gib"]
        + VRAM_MARGIN_GIB
    )

    if measured["partial_gpu_counter_coverage"]:
        measured_vram += PARTIAL_COVERAGE_MARGIN_GIB

    return {
        "model": model,
        "model_identity": identity,
        "gpu_name": baseline["gpu_name"],
        "gpu_capacity_gib": baseline["gpu_capacity_gib"],
        "context": NUM_CTX,
        "generation_limit": NUM_PREDICT,
        "thinking": thinking,
        "prompt_tokens": response["prompt_eval_count"],
        "generated_tokens": response["eval_count"],
        "sample_count": measured["sample_count"],
        "active_model_samples": measured["active_model_samples"],
        "measured_ram_delta_gib": measured[
            "observed_ram_consumption_delta_gib"
        ],
        "measured_vram_delta_gib": measured[
            "observed_gpu_consumption_delta_gib"
        ],
        "required_free_ram_gib": max(
            estimated_ram, measured_ram
        ),
        "required_free_vram_gib": max(
            estimated_vram, measured_vram
        ),
        "evidence_sha256": digest_json(evidence),
        "qualification": "benchmark_workload_candidate",
        "production_authorized": False,
    }


def build_registry(entries):
    """Build a registry containing evidence and derived profiles."""

    records = []
    names = set()

    for evidence, identity in entries:
        profile = build_profile(evidence, identity)

        if profile["model"] in names:
            raise ValueError("Duplicate model profile.")

        names.add(profile["model"])

        records.append({
            "profile": profile,
            "evidence": evidence,
        })

    if not records:
        raise ValueError("No workload profiles supplied.")

    return {
        "registry_version": REGISTRY_VERSION,
        "record_count": len(records),
        "records": records,
        "records_sha256": digest_json(records),
    }


def read_registry(path):
    """Read and revalidate all stored profiles and evidence."""

    registry = json.loads(
        Path(path).read_text(encoding="utf-8")
    )

    if registry["registry_version"] != REGISTRY_VERSION:
        raise ValueError("Unsupported registry version.")

    records = registry["records"]

    if (
        registry["record_count"] != len(records)
        or registry["records_sha256"] != digest_json(records)
    ):
        raise ValueError("Registry integrity mismatch.")

    checked = build_registry([
        (
            record["evidence"],
            record["profile"]["model_identity"],
        )
        for record in records
    ])

    if checked != registry:
        raise ValueError("Derived profile mismatch.")

    return registry


def evaluate_profile(profile, identity, snapshot, context, generation_limit):
    """Read-only readiness check, never an execution authorization."""

    reasons = []

    if profile["model_identity"] != identity:
        reasons.append("Model identity changed.")

    if (
        profile["gpu_name"] != snapshot.gpu_name
        or profile["gpu_capacity_gib"] != snapshot.gpu_capacity_gib
    ):
        reasons.append("GPU hardware changed.")

    if (
        context != profile["context"]
        or generation_limit != profile["generation_limit"]
    ):
        reasons.append("Unqualified workload configuration.")

    if snapshot.active_models:
        reasons.append("Another model is loaded.")

    if len(snapshot.missing_gpu_identities) > 1:
        reasons.append("Insufficient GPU counter coverage.")

    free_vram = (
        snapshot.gpu_capacity_gib
        - snapshot.dedicated_gpu_used_gib
    )

    if (
        not valid_number(snapshot.free_ram_gib)
        or not valid_number(free_vram)
        or free_vram > snapshot.gpu_capacity_gib
    ):
        reasons.append("Invalid current resource measurements.")

    if snapshot.free_ram_gib < profile["required_free_ram_gib"]:
        reasons.append("Insufficient RAM headroom.")

    if free_vram < profile["required_free_vram_gib"]:
        reasons.append("Insufficient VRAM headroom.")

    return {
        "model": profile["model"],
        "resource_ready": not reasons,
        "available_ram_gib": snapshot.free_ram_gib,
        "available_vram_gib": free_vram,
        "required_ram_gib": profile["required_free_ram_gib"],
        "required_vram_gib": profile["required_free_vram_gib"],
        "reasons": reasons,
        "production_authorized": False,
        "generation_authorized": False,
    }
