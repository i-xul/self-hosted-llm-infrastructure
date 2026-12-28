"""Conservative admission policy for first model calibration."""

import math

from dataclasses import asdict, is_dataclass

from workbench.model_resource_estimator import (
    estimate_model,
    verify_metadata,
)


POLICY_VERSION = "1.0.0"

GIB = 1024 ** 3

MAX_MODEL_SIZE_GIB = 6.0
CALIBRATION_CONTEXT = 4096
CALIBRATION_GENERATION_LIMIT = 64

RAM_RESERVE_GIB = 3.0
RAM_RUNTIME_ALLOWANCE_GIB = 4.0
GPU_RESERVE_GIB = 1.5
PARTIAL_COUNTER_RESERVE_GIB = 0.5
ADDITIONAL_GPU_ALLOWANCE_GIB = 1.0

SUPPORTED_ARCHITECTURES = {
    "qwen3",
    "qwen2",
    "llama",
}

SUPPORTED_CAPABILITIES = {
    "completion",
    "thinking",
    "tools",
}


def positive_integer(value):
    return type(value) is int and value > 0


def valid_number(value):
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(value)
        and value >= 0
    )


def evaluate_calibration_admission(
    metadata,
    model,
    snapshot,
    identity,
    *,
    context=CALIBRATION_CONTEXT,
    generation_limit=CALIBRATION_GENERATION_LIMIT,
):
    """Evaluate one bounded calibration without loading a model."""

    models = verify_metadata(metadata)

    matches = [
        item for item in models
        if item["name"] == model
    ]

    if len(matches) != 1:
        raise ValueError("Model missing from verified metadata.")

    fixture = matches[0]

    if is_dataclass(snapshot):
        snapshot = asdict(snapshot)

    result = {
        "policy_version": POLICY_VERSION,
        "model": model,
        "digest": fixture["digest"],
        "ollama_version": metadata["ollama_version"],
        "metadata_sha256": metadata["metadata_sha256"],
        "context": context,
        "generation_limit": generation_limit,
        "admitted": False,
        "mode": "blocked",
        "scope": "initial_calibration_only",
        "resource_profile_admitted": False,
        "required_ram_gib": None,
        "required_free_vram_gib": None,
        "available_ram_gib": None,
        "available_vram_gib": None,
        "partial_gpu_counter_coverage": None,
        "estimate": None,
        "reasons": [],
        "generation_requests": 0,
        "cloud_api_requests": 0,
    }

    reasons = result["reasons"]

    if (
        identity.get("model") != model
        or identity.get("digest") != fixture["digest"]
        or identity.get("ollama_version")
        != metadata["ollama_version"]
    ):
        reasons.append("Model or Ollama identity mismatch.")

    if type(context) is not int or context != CALIBRATION_CONTEXT:
        reasons.append("Unsupported initial calibration context.")

    if (
        type(generation_limit) is not int
        or generation_limit != CALIBRATION_GENERATION_LIMIT
    ):
        reasons.append("Unsupported calibration generation budget.")

    if fixture.get("architecture") not in SUPPORTED_ARCHITECTURES:
        reasons.append("Architecture requires separate calibration policy.")

    if fixture.get("format") != "gguf":
        reasons.append("Unsupported model format.")

    if fixture.get("quantization") != "Q4_K_M":
        reasons.append("Unsupported initial calibration quantization.")

    size = fixture.get("size_bytes")

    if not positive_integer(size):
        reasons.append("Invalid model payload size.")
    elif size / GIB > MAX_MODEL_SIZE_GIB:
        reasons.append("Model exceeds initial calibration size limit.")

    if fixture.get("expert_count") not in (None, 0):
        reasons.append("Mixture-of-experts models require separate policy.")

    if fixture.get("expert_used_count") not in (None, 0):
        reasons.append("Active expert metadata requires separate policy.")

    capabilities = fixture.get("capabilities")

    if (
        not isinstance(capabilities, list)
        or not all(isinstance(item, str) for item in capabilities)
        or "completion" not in capabilities
        or not set(capabilities).issubset(SUPPORTED_CAPABILITIES)
    ):
        reasons.append("Unsupported or incomplete model capabilities.")

    fields = (
        "context_length",
        "block_count",
        "embedding_length",
        "attention_head_count",
        "attention_head_count_kv",
    )

    for field in fields:
        if not positive_integer(fixture.get(field)):
            reasons.append(f"Incomplete scalar metadata: {field}")

    maximum_context = fixture.get("context_length")

    if (
        positive_integer(maximum_context)
        and type(context) is int
        and context > maximum_context
    ):
        reasons.append("Context exceeds model capability.")

    for field in (
        "attention_key_length",
        "attention_value_length",
    ):
        value = fixture.get(field)

        if value is not None and not positive_integer(value):
            reasons.append(f"Unsupported attention metadata: {field}")

    active_models = snapshot.get("active_models")

    if not isinstance(active_models, (tuple, list)):
        reasons.append("Active model status unavailable.")
    elif active_models:
        reasons.append("Another model is already loaded.")

    missing = snapshot.get("missing_gpu_identities")

    if not isinstance(missing, (tuple, list)):
        reasons.append("GPU counter coverage unavailable.")
    elif len(missing) > 1:
        reasons.append("Too many missing GPU counter identities.")
    else:
        result["partial_gpu_counter_coverage"] = bool(missing)

    if snapshot.get("gpu_name") != "AMD Radeon RX 7800 XT":
        reasons.append("GPU identity has not been validated.")

    free_ram = snapshot.get("free_ram_gib")
    gpu_used = snapshot.get("dedicated_gpu_used_gib")
    gpu_capacity = snapshot.get("gpu_capacity_gib")

    if not all(
        valid_number(value)
        for value in (free_ram, gpu_used, gpu_capacity)
    ):
        reasons.append("Invalid resource measurements.")
    elif gpu_capacity <= 0 or gpu_used > gpu_capacity:
        reasons.append("Invalid GPU capacity or usage.")
    else:
        result["available_ram_gib"] = free_ram
        result["available_vram_gib"] = gpu_capacity - gpu_used

    if reasons:
        return result

    try:
        estimate = estimate_model(
            fixture,
            context,
            snapshot,
        )
    except (ValueError, KeyError, TypeError, OverflowError) as error:
        reasons.append(f"Resource estimation failed: {error}")
        return result

    result["estimate"] = estimate

    if (
        estimate["kv_cache_status"] != "estimated"
        or estimate["full_gpu_scenario_gib"] is None
    ):
        reasons.append("Complete attention estimate required.")
        return result

    if estimate["planning_status"] != "full_gpu_candidate":
        reasons.append("Initial calibration requires full GPU fit.")

    required_ram = (
        size / GIB
        + RAM_RUNTIME_ALLOWANCE_GIB
        + RAM_RESERVE_GIB
    )

    required_vram = (
        estimate["full_gpu_scenario_gib"]
        + ADDITIONAL_GPU_ALLOWANCE_GIB
        + GPU_RESERVE_GIB
        + (
            PARTIAL_COUNTER_RESERVE_GIB
            if missing else 0.0
        )
    )

    result["required_ram_gib"] = round(required_ram, 4)
    result["required_free_vram_gib"] = round(required_vram, 4)

    if free_ram < required_ram:
        reasons.append("Insufficient physical RAM headroom.")

    if gpu_capacity - gpu_used < required_vram:
        reasons.append("Insufficient dedicated VRAM headroom.")

    if not reasons:
        result["admitted"] = True
        result["mode"] = "bounded_initial_calibration"

    return result
