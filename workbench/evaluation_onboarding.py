"""Conservative workload planning for newly installed local models."""

from dataclasses import asdict

from workbench.calibration_admission import (
    evaluate_calibration_admission,
    ADDITIONAL_GPU_ALLOWANCE_GIB,
    GPU_RESERVE_GIB,
    PARTIAL_COUNTER_RESERVE_GIB,
)
from workbench.evaluation_engine import NUM_CTX, NUM_PREDICT
from workbench.model_resource_estimator import (
    estimate_model,
    verify_metadata,
)
from workbench.resource_admission import (
    MODEL_ESTIMATES,
    evaluate_admission,
    validate_snapshot,
)


ONBOARDING_VERSION = "1.0.0"


def plan_model_onboarding(metadata, model, snapshot):
    """Assess workload eligibility without authorizing inference."""

    validate_snapshot(snapshot)

    matches = [
        item for item in verify_metadata(metadata)
        if item["name"] == model
    ]

    if len(matches) != 1:
        raise ValueError("Selected model metadata unavailable.")

    fixture = matches[0]

    identity = {
        "model": model,
        "digest": fixture["digest"],
        "ollama_version": metadata["ollama_version"],
    }

    result = {
        "onboarding_version": ONBOARDING_VERSION,
        "model": model,
        "model_identity": identity,
        "metadata_sha256": metadata["metadata_sha256"],
        "context": NUM_CTX,
        "generation_limit": NUM_PREDICT,
        "status": "blocked",
        "existing_profile": model in MODEL_ESTIMATES,
        "candidate_for_calibration": False,
        "production_authorized": False,
        "generation_authorized": False,
        "generation_requests": 0,
        "cloud_api_requests": 0,
        "required_ram_gib": None,
        "required_vram_gib": None,
        "available_ram_gib": snapshot.free_ram_gib,
        "available_vram_gib": (
            snapshot.gpu_capacity_gib
            - snapshot.dedicated_gpu_used_gib
        ),
        "reasons": [],
    }

    reasons = result["reasons"]

    if model in MODEL_ESTIMATES:
        decision = evaluate_admission(
            model,
            snapshot,
            num_ctx=NUM_CTX,
        )

        result.update({
            "status": (
                "existing_profile_ready"
                if decision["admitted"]
                else "existing_profile_blocked"
            ),
            "existing_decision": decision,
            "required_ram_gib": (
                decision["adjusted_required_ram_gib"]
            ),
            "required_vram_gib": (
                decision["requirements"][
                    "required_free_vram_gib"
                ]
            ),
            "reasons": decision["reasons"],
        })

        return result

    diagnostic = evaluate_calibration_admission(
        metadata,
        model,
        snapshot,
        identity,
    )

    result["diagnostic_preflight"] = diagnostic

    if not diagnostic["admitted"]:
        reasons.extend(diagnostic["reasons"])
        return result

    try:
        workload = estimate_model(
            fixture,
            NUM_CTX,
            asdict(snapshot),
        )
    except (ValueError, KeyError, TypeError, OverflowError) as error:
        reasons.append(f"Workload estimation failed: {error}")
        return result

    result["workload_estimate"] = workload

    if (
        workload["kv_cache_status"] != "estimated"
        or workload["full_gpu_scenario_gib"] is None
    ):
        reasons.append("Complete workload memory estimate required.")
        return result

    if workload["planning_status"] != "full_gpu_candidate":
        reasons.append("New model qualification requires full GPU fit.")

    diagnostic_kv = diagnostic["estimate"]["kv_cache_gib"]
    workload_kv = workload["kv_cache_gib"]

    additional_kv = max(
        0.0,
        workload_kv - diagnostic_kv,
    )

    required_ram = (
        diagnostic["required_ram_gib"]
        + additional_kv
    )

    required_vram = (
        workload["full_gpu_scenario_gib"]
        + ADDITIONAL_GPU_ALLOWANCE_GIB
        + GPU_RESERVE_GIB
        + (
            PARTIAL_COUNTER_RESERVE_GIB
            if snapshot.missing_gpu_identities else 0.0
        )
    )

    result["required_ram_gib"] = round(required_ram, 4)
    result["required_vram_gib"] = round(required_vram, 4)

    if snapshot.free_ram_gib < required_ram:
        reasons.append("Insufficient benchmark RAM headroom.")

    if result["available_vram_gib"] < required_vram:
        reasons.append("Insufficient benchmark VRAM headroom.")

    if not reasons:
        result["status"] = "workload_calibration_candidate"
        result["candidate_for_calibration"] = True

    return result


def plan_installed_models(metadata, snapshot):
    """Assess every verified installed model."""

    models = verify_metadata(metadata)

    names = [item["name"] for item in models]

    if len(names) != len(set(names)):
        raise ValueError("Duplicate installed model names.")

    decisions = [
        plan_model_onboarding(metadata, name, snapshot)
        for name in names
    ]

    return {
        "onboarding_version": ONBOARDING_VERSION,
        "metadata_sha256": metadata["metadata_sha256"],
        "ollama_version": metadata["ollama_version"],
        "snapshot": asdict(snapshot),
        "context": NUM_CTX,
        "generation_limit": NUM_PREDICT,
        "model_count": len(decisions),
        "decisions": decisions,
        "generation_authorized": False,
        "generation_requests": 0,
        "cloud_api_requests": 0,
    }
