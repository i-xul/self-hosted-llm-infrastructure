"""Shadow-mode admission using measured resource profiles."""

from dataclasses import asdict, is_dataclass

from workbench.measured_resource_profiles import (
    build_profile_candidate,
)

from workbench.calibration_admission import (
    evaluate_calibration_admission,
)

from workbench.resource_admission import (
    MODEL_ESTIMATES,
    evaluate_admission,
)


ADMISSION_VERSION = "1.0.0"


def evaluate_measured_admission(
    metadata,
    records,
    model,
    snapshot,
    identity,
    *,
    context=4096,
    generation_limit=64,
):
    """Evaluate routing eligibility without authorizing generation."""

    result = {
        "admission_version": ADMISSION_VERSION,
        "model": model,
        "context": context,
        "generation_limit": generation_limit,
        "shadow_mode": True,
        "production_admitted": False,
        "generation_authorized": False,
        "generation_requests": 0,
        "cloud_api_requests": 0,
        "would_admit_diagnostic": False,
        "existing_profile_admitted": None,
        "required_free_ram_gib": None,
        "required_free_vram_gib": None,
        "reasons": [],
    }

    reasons = result["reasons"]

    if model in MODEL_ESTIMATES:
        existing = evaluate_admission(
            model,
            snapshot,
            num_ctx=context,
        )

        result.update({
            "status": "existing_profile",
            "source": "predefined",
            "existing_profile_admitted": existing["admitted"],
            "existing_decision": existing,
        })

        return result

    result.update({
        "status": "blocked",
        "source": "measured",
    })

    if type(context) is not int or context != 4096:
        reasons.append("Unvalidated measured-profile context.")
        return result

    if type(generation_limit) is not int or generation_limit != 64:
        reasons.append("Unvalidated measured-profile generation budget.")
        return result

    profile = build_profile_candidate(
        metadata,
        records,
        model,
        context=context,
    )

    result["profile"] = profile

    if profile["status"] != "profile_candidate":
        reasons.extend(profile["reasons"])
        return result

    if (
        profile["production_admitted"] is not False
        or profile["admission_granted"] is not False
        or profile["qualification"] != "diagnostic_workload_only"
    ):
        reasons.append("Unexpected profile qualification.")
        return result

    if (
        identity.get("model") != model
        or identity.get("digest") != profile["digest"]
        or identity.get("ollama_version") != profile["ollama_version"]
    ):
        reasons.append("Measured profile identity mismatch.")
        return result

    resources = (
        asdict(snapshot)
        if is_dataclass(snapshot)
        else snapshot
    )

    if (
        resources["gpu_name"] != profile["gpu_name"]
        or resources["gpu_capacity_gib"]
        != profile["gpu_capacity_gib"]
    ):
        reasons.append("GPU hardware identity mismatch.")
        return result

    calibration_policy = evaluate_calibration_admission(
        metadata,
        model,
        snapshot,
        identity,
        context=context,
        generation_limit=generation_limit,
    )

    result["calibration_policy"] = calibration_policy

    if not calibration_policy["admitted"]:
        reasons.extend(calibration_policy["reasons"])
        return result

    measured_ram = profile["required_free_ram_gib"]
    measured_vram = profile["required_free_vram_gib"]

    required_ram = max(
        measured_ram,
        calibration_policy["required_ram_gib"],
    )

    required_vram = max(
        measured_vram,
        calibration_policy["required_free_vram_gib"],
    )

    result.update({
        "required_free_ram_gib": required_ram,
        "required_free_vram_gib": required_vram,
        "measured_required_free_ram_gib": measured_ram,
        "measured_required_free_vram_gib": measured_vram,
        "available_ram_gib": calibration_policy["available_ram_gib"],
        "available_vram_gib": calibration_policy["available_vram_gib"],
    })

    if result["available_ram_gib"] < required_ram:
        reasons.append("Insufficient RAM for measured profile.")

    if result["available_vram_gib"] < required_vram:
        reasons.append("Insufficient VRAM for measured profile.")

    if not reasons:
        result["status"] = "diagnostic_candidate"
        result["would_admit_diagnostic"] = True

    return result
