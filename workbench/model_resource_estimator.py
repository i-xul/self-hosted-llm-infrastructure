"""Preliminary model resource estimates, not admission decisions."""

import argparse
import hashlib
import json
import math

from dataclasses import asdict
from pathlib import Path

from workbench.resource_admission import read_snapshot


ESTIMATOR_VERSION = "1.0.0"

GIB = 1024 ** 3

KV_BYTES_PER_ELEMENT = 2

GPU_RESERVE_GIB = 0.75
GPU_RUNTIME_ALLOWANCE_GIB = 1.5

RAM_RESERVE_GIB = 3.0
CPU_RUNTIME_ALLOWANCE_GIB = 2.0

SPILL_MULTIPLIER = 1.25

FALLBACK_HEAD_DIM_ARCHITECTURES = {
    "llama",
    "qwen2",
    "phi3",
}

SUPPORTED_ATTENTION_ARCHITECTURES = {
    "llama",
    "qwen2",
    "qwen3",
    "qwen3moe",
    "phi3",
    "gemma3",
    "mistral3",
    "qwen35",
}


def positive_integer(value):
    return type(value) is int and value > 0


def layer_values(value, layers):
    """Expand scalar metadata or validate per-layer values."""

    if type(value) is int and value >= 0:
        return [value] * layers

    if (
        isinstance(value, list)
        and len(value) == layers
        and all(type(item) is int and item >= 0 for item in value)
    ):
        return value

    return None


def estimate_kv_cache(model, context):
    """Estimate full-context FP16 attention KV storage."""

    architecture = model.get("architecture")
    layers = model.get("block_count")

    if (
        architecture not in SUPPORTED_ATTENTION_ARCHITECTURES
        or not positive_integer(layers)
    ):
        return {
            "kv_cache_bytes": None,
            "kv_cache_gib": None,
            "status": "unsupported",
            "notes": ["Unsupported architecture or missing layer count."],
        }

    heads = layer_values(
        model.get("attention_head_count_kv"),
        layers,
    )

    if heads is None:
        return {
            "kv_cache_bytes": None,
            "kv_cache_gib": None,
            "status": "incomplete",
            "notes": ["KV head metadata unavailable."],
        }

    keys = layer_values(
        model.get("attention_key_length"),
        layers,
    )

    values = layer_values(
        model.get("attention_value_length"),
        layers,
    )

    notes = []

    if keys is None or values is None:
        embedding = model.get("embedding_length")
        attention_heads = model.get("attention_head_count")

        if (
            architecture in FALLBACK_HEAD_DIM_ARCHITECTURES
            and positive_integer(embedding)
            and positive_integer(attention_heads)
            and embedding % attention_heads == 0
        ):
            dimension = embedding // attention_heads

            if keys is None:
                keys = [dimension] * layers

            if values is None:
                values = [dimension] * layers

            notes.append(
                "Missing head dimensions inferred from metadata."
            )

    if keys is None or values is None:
        return {
            "kv_cache_bytes": None,
            "kv_cache_gib": None,
            "status": "incomplete",
            "notes": ["Attention head dimensions unavailable."],
        }

    if any(
        h > 0 and (k <= 0 or v <= 0)
        for h, k, v in zip(heads, keys, values)
    ):
        raise ValueError("Invalid attention dimensions.")

    total = sum(
        head_count * (key_length + value_length)
        for head_count, key_length, value_length
        in zip(heads, keys, values)
    )

    cache_bytes = (
        total * context * KV_BYTES_PER_ELEMENT
    )

    status = "estimated"

    if architecture == "qwen35" or any(h == 0 for h in heads):
        status = "partial_hybrid"

        notes.append(
            "Attention KV cache only; hybrid recurrent "
            "state and other architecture buffers are not included."
        )

    if model.get("sliding_window"):
        notes.append(
            "Full-context allocation assumed; sliding-window "
            "optimizations are not credited."
        )

    return {
        "kv_cache_bytes": cache_bytes,
        "kv_cache_gib": round(cache_bytes / GIB, 4),
        "status": status,
        "attention_layers": sum(h > 0 for h in heads),
        "notes": notes,
    }


def estimate_model(model, context, snapshot):
    """Build a hypothetical memory allocation scenario."""

    if not positive_integer(context):
        raise ValueError("Invalid context length.")

    maximum = model.get("context_length")

    if positive_integer(maximum) and context > maximum:
        raise ValueError("Requested context exceeds model metadata.")

    size = model.get("size_bytes")

    if not positive_integer(size):
        raise ValueError("Invalid model size.")

    capacity = snapshot["gpu_capacity_gib"]
    used = snapshot["dedicated_gpu_used_gib"]
    free_ram = snapshot["free_ram_gib"]

    for value in (capacity, used, free_ram):
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value < 0
        ):
            raise ValueError("Invalid resource snapshot.")

    if capacity <= 0 or used > capacity:
        raise ValueError("Invalid GPU memory measurement.")

    weights_gib = size / GIB

    kv = estimate_kv_cache(model, context)

    gpu_free = max(0, capacity - used)

    gpu_budget = max(
        0,
        gpu_free - GPU_RESERVE_GIB,
    )

    ram_budget = max(
        0,
        free_ram - RAM_RESERVE_GIB,
    )

    result = {
        "model": model["name"],
        "digest": model["digest"],
        "architecture": model.get("architecture"),
        "context": context,
        "model_payload_gib": round(weights_gib, 4),
        "kv_cache_gib": kv["kv_cache_gib"],
        "kv_cache_status": kv["status"],
        "available_gpu_budget_gib": round(gpu_budget, 4),
        "available_ram_budget_gib": round(ram_budget, 4),
        "full_gpu_scenario_gib": None,
        "potential_spill_gib": None,
        "mixed_ram_scenario_gib": None,
        "planning_status": "insufficient_metadata",
        "admission_granted": False,
        "calibration_required": True,
        "notes": list(kv["notes"]),
    }

    if model.get("expert_count"):
        result["notes"].append(
            "MoE model: full model payload is included."
        )

    if snapshot.get("active_models"):
        result["notes"].append(
            "Other loaded models affect current resource availability."
        )

    if snapshot.get("missing_gpu_identities"):
        result["notes"].append(
            "GPU counter coverage is partial."
        )

    if kv["kv_cache_bytes"] is None:
        return result

    kv_gib = kv["kv_cache_bytes"] / GIB

    full_gpu = (
        weights_gib + kv_gib + GPU_RUNTIME_ALLOWANCE_GIB
    )

    spill = max(
        0,
        full_gpu - gpu_budget,
    )

    mixed_ram = (
        CPU_RUNTIME_ALLOWANCE_GIB
        + spill * SPILL_MULTIPLIER
    )

    if kv["status"] == "partial_hybrid":
        planning_status = "partial_hybrid_estimate"
    elif gpu_budget < GPU_RUNTIME_ALLOWANCE_GIB + kv_gib:
        planning_status = "allocation_unknown"
    elif spill == 0 and mixed_ram <= ram_budget:
        planning_status = "full_gpu_candidate"
    elif mixed_ram <= ram_budget:
        planning_status = "mixed_memory_candidate"
    else:
        planning_status = "estimated_resource_shortfall"

    result.update({
        "full_gpu_scenario_gib": round(full_gpu, 4),
        "potential_spill_gib": round(spill, 4),
        "mixed_ram_scenario_gib": round(mixed_ram, 4),
        "planning_status": planning_status,
    })

    return result


def verify_metadata(report):
    models = report["models"]

    if report["model_count"] != len(models):
        raise ValueError("Metadata model count mismatch.")

    calculated = hashlib.sha256(
        json.dumps(
            models,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")
    ).hexdigest()

    if calculated != report["metadata_sha256"]:
        raise ValueError("Metadata integrity check failed.")

    return models


def build_estimates(metadata, snapshot, contexts):
    models = verify_metadata(metadata)

    estimates = []

    for model in models:
        for context in contexts:
            estimates.append(
                estimate_model(model, context, snapshot)
            )

    return {
        "estimator_version": ESTIMATOR_VERSION,
        "metadata_sha256": metadata["metadata_sha256"],
        "ollama_version": metadata["ollama_version"],
        "model_count": len(models),
        "contexts": list(contexts),
        "estimate_count": len(estimates),
        "snapshot": snapshot,
        "assumptions": {
            "kv_bytes_per_element": KV_BYTES_PER_ELEMENT,
            "gpu_reserve_gib": GPU_RESERVE_GIB,
            "gpu_runtime_allowance_gib": GPU_RUNTIME_ALLOWANCE_GIB,
            "ram_reserve_gib": RAM_RESERVE_GIB,
            "cpu_runtime_allowance_gib": CPU_RUNTIME_ALLOWANCE_GIB,
            "spill_multiplier": SPILL_MULTIPLIER,
        },
        "estimates": estimates,
        "limitations": [
            "Estimates are hypothetical, not measured allocations.",
            "Model package size approximates model payload.",
            "Runtime allowances are heuristic planning values.",
            "FP16 full-context KV cache is assumed.",
            "Hybrid state and backend-specific buffers may be missing.",
            "Actual CPU/GPU allocation depends on the inference backend.",
            "No estimate grants permission to run a model.",
        ],
        "generation_requests": 0,
        "cloud_api_requests": 0,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Estimate local model resource requirements."
    )

    parser.add_argument(
        "--metadata",
        required=True,
        type=Path,
    )

    parser.add_argument(
        "--output",
        required=True,
        type=Path,
    )

    args = parser.parse_args()

    metadata = json.loads(
        args.metadata.read_text(encoding="utf-8")
    )

    report = build_estimates(
        metadata,
        asdict(read_snapshot()),
        (4096, 8192, 12288),
    )

    args.output.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with args.output.open("x", encoding="utf-8") as file:
        json.dump(
            report,
            file,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )

        file.write(chr(10))

    print(json.dumps({
        "model_count": report["model_count"],
        "estimate_count": report["estimate_count"],
        "output": str(args.output.resolve()),
        "generation_requests": 0,
        "cloud_api_requests": 0,
    }, indent=2))


if __name__ == "__main__":
    main()
