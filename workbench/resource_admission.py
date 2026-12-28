"""Resource-aware admission for local model generation."""

import json
import math
import subprocess
import sys
import urllib.request

from dataclasses import dataclass

from workbench.windows_gpu import (
    choose_target_adapter,
    counter_measurement_for_adapter,
    enumerate_adapters,
)

from workbench.repository_model_profiles import (
    generate_profile_local,
)


GIB = 1024 ** 3

GPU_CAPACITY_GIB = 16368 / 1024
RAM_RESERVE_GIB = 3.0
VRAM_RESERVE_GIB = 0.5
PARTIAL_COUNTER_RESERVE_GIB = 0.25
MAX_VRAM_SHORTFALL_GIB = 2.0
SPILL_RAM_MULTIPLIER = 1.25

REFERENCE_CONTEXT = 8192

MODEL_ESTIMATES = {
    "qwen3.6:27b-q4_K_M": (5.138, 14.145),
    "devstral-small-2:24b": (14.993, 14.048),
    "qwen3-coder:30b-a3b-q4_K_M": (16.986, 14.760),
    "qwen2.5-coder:32b-instruct-q4_K_M": (19.817, 14.758),
}


class ResourceAdmissionError(RuntimeError):
    """Generation blocked by resource admission."""


@dataclass(frozen=True)
class ResourceSnapshot:
    free_ram_gib: float
    dedicated_gpu_used_gib: float
    active_models: tuple[str, ...] = ()
    gpu_capacity_gib: float = GPU_CAPACITY_GIB
    gpu_name: str = "AMD Radeon RX 7800 XT"
    missing_gpu_identities: tuple[tuple[int, int], ...] = ()


def read_snapshot():
    """Collect physical RAM, GPU counters and Ollama model state."""

    script = """
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)

$OS = Get-CimInstance Win32_OperatingSystem

$Controllers = @(
    Get-CimInstance Win32_VideoController |
        Where-Object { $_.Name -match 'RX 7800 XT' }
)

$GPU = @(
    Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUAdapterMemory |
        Where-Object { $_.Name -and $_.Name -ne '_Total' }
)

if ($GPU.Count -eq 0) {
    throw 'GPU adapter memory counters unavailable.'
}

foreach ($Adapter in $GPU) {
    if ($null -eq $Adapter.DedicatedUsage) {
        throw 'Missing dedicated GPU memory measurement.'
    }
}

$Counters = @(
    foreach ($Adapter in $GPU) {
        [PSCustomObject]@{
            name = [string]$Adapter.Name
            dedicated_bytes = [uint64]$Adapter.DedicatedUsage
        }
    }
)

[PSCustomObject]@{
    free_ram_bytes = [uint64]$OS.FreePhysicalMemory * 1024
    gpu_counters = $Counters
    target_controller_count = $Controllers.Count
    gpu_adapter_count = $GPU.Count
} | ConvertTo-Json -Compress
"""

    try:
        process = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                script,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=True,
        )

        memory = json.loads(process.stdout)

        if memory["gpu_adapter_count"] < 1:
            raise ValueError("No GPU memory counters.")

        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({})
        )

        with opener.open(
            "http://127.0.0.1:11434/api/ps",
            timeout=10,
        ) as response:
            state = json.load(response)

        adapter = choose_target_adapter(
            enumerate_adapters(),
            verified_controller_count=memory["target_controller_count"],
        )
        measurement = counter_measurement_for_adapter(
            adapter, memory["gpu_counters"],
            allow_partial=True,
        )

        models = state["models"]

        if not isinstance(models, list):
            raise ValueError("Unexpected Ollama model state.")

        active_models = tuple(
            item.get("name") or item.get("model") or "unknown"
            for item in models
        )

        snapshot = ResourceSnapshot(
            free_ram_gib=memory["free_ram_bytes"] / GIB,
            dedicated_gpu_used_gib=measurement["dedicated_bytes"] / GIB,
            missing_gpu_identities=measurement["missing_identities"],
            gpu_capacity_gib=adapter.dedicated_bytes / GIB,
            gpu_name=adapter.name,
            active_models=active_models,
        )

        validate_snapshot(snapshot)

        return snapshot

    except Exception as error:
        raise ResourceAdmissionError(
            f"Resource monitoring unavailable: {error}"
        ) from error


def validate_snapshot(snapshot):
    """Reject invalid or missing resource measurements."""

    if snapshot.gpu_capacity_gib <= 0:
        raise ResourceAdmissionError("Invalid GPU capacity.")

    for value in (
        snapshot.free_ram_gib,
        snapshot.dedicated_gpu_used_gib,
        snapshot.gpu_capacity_gib,
    ):
        if not math.isfinite(value) or value < 0:
            raise ResourceAdmissionError(
                "Invalid resource measurement."
            )


def estimate_requirements(model, num_ctx=REFERENCE_CONTEXT):
    """Estimate memory admission thresholds."""

    if model not in MODEL_ESTIMATES:
        raise ResourceAdmissionError(
            f"No measured resource profile: {model}"
        )

    if (
        isinstance(num_ctx, bool)
        or not isinstance(num_ctx, int)
        or num_ctx < 1
        or num_ctx > 12288
    ):
        raise ResourceAdmissionError(
            "Context size outside calibrated routing limits."
        )

    ram_delta, vram_peak = MODEL_ESTIMATES[model]

    extra_blocks = math.ceil(
        max(0, num_ctx - REFERENCE_CONTEXT) / 4096
    )

    return {
        "required_free_ram_gib": (
            ram_delta + RAM_RESERVE_GIB + extra_blocks
        ),
        "required_free_vram_gib": (
            vram_peak + VRAM_RESERVE_GIB + extra_blocks * 0.5
        ),
    }


def evaluate_admission(
    model,
    snapshot,
    num_ctx=REFERENCE_CONTEXT,
):
    """Return admission decision and reasons."""

    validate_snapshot(snapshot)

    required = estimate_requirements(model, num_ctx)

    if snapshot.missing_gpu_identities:
        required["required_free_vram_gib"] += (
            PARTIAL_COUNTER_RESERVE_GIB
        )

    free_vram = max(
        0.0,
        snapshot.gpu_capacity_gib - snapshot.dedicated_gpu_used_gib,
    )

    reasons = []

    vram_shortfall = max(
        0.0,
        required["required_free_vram_gib"] - free_vram,
    )

    extra_ram = vram_shortfall * SPILL_RAM_MULTIPLIER
    adjusted_ram = (
        required["required_free_ram_gib"] + extra_ram
    )

    if snapshot.active_models:
        reasons.append(
            "Loaded Ollama models: "
            + ", ".join(snapshot.active_models)
        )

    if snapshot.free_ram_gib < adjusted_ram:
        reasons.append(
            f"RAM: {snapshot.free_ram_gib:.2f} GiB available; "
            f"{adjusted_ram:.2f} GiB required"
        )

    if vram_shortfall > MAX_VRAM_SHORTFALL_GIB:
        reasons.append(
            f"VRAM: {free_vram:.2f} GiB estimated available; "
            f"{required['required_free_vram_gib']:.2f} GiB required"
        )

    return {
        "model": model,
        "admitted": not reasons,
        "admission_mode": (
            "blocked" if reasons else
            "mixed_estimate" if vram_shortfall else "normal"
        ),
        "gpu_name": snapshot.gpu_name,
        "gpu_counter_coverage": (
            "partial" if snapshot.missing_gpu_identities else "complete"
        ),
        "missing_gpu_identities": snapshot.missing_gpu_identities,
        "gpu_capacity_gib": snapshot.gpu_capacity_gib,
        "estimated_vram_shortfall_gib": vram_shortfall,
        "estimated_extra_ram_gib": extra_ram,
        "adjusted_required_ram_gib": adjusted_ram,
        "free_ram_gib": snapshot.free_ram_gib,
        "estimated_free_vram_gib": free_vram,
        "requirements": required,
        "reasons": reasons,
    }


def select_admitted_models(models):
    """Preserve routing order while excluding unsafe models."""

    snapshot = read_snapshot()
    admitted = []

    for model in models:
        decision = evaluate_admission(model, snapshot)

        if decision["admitted"]:
            admitted.append(model)
            print(
                f"Resource admission: {model}: admitted",
                file=sys.stderr,
            )
        else:
            print(
                f"Resource admission: {model}: blocked: "
                + "; ".join(decision["reasons"]),
                file=sys.stderr,
            )

    if not admitted:
        raise ResourceAdmissionError(
            "No selected models satisfy resource requirements."
        )

    return admitted


def generate_guarded_profile_local(
    model,
    prompt,
    *,
    num_ctx=4096,
    num_predict=2048,
    keep_alive=0,
):
    """Recheck resources immediately before every generation."""

    snapshot = read_snapshot()

    decision = evaluate_admission(
        model,
        snapshot,
        num_ctx=num_ctx,
    )

    if not decision["admitted"]:
        raise ResourceAdmissionError(
            f"Generation blocked for {model}: "
            + "; ".join(decision["reasons"])
        )

    return generate_profile_local(
        model,
        prompt,
        num_ctx=num_ctx,
        num_predict=num_predict,
        **(
            {"keep_alive": keep_alive}
            if keep_alive != 0 else {}
        ),
    )


def main():
    """Print a read-only resource admission report."""

    snapshot = read_snapshot()

    print(f"Selected GPU: {snapshot.gpu_name}")
    if snapshot.missing_gpu_identities:
        print("GPU counter coverage: PARTIAL")
        print(f"Unobserved identities: {snapshot.missing_gpu_identities}")
        print(f"Additional VRAM reserve: {PARTIAL_COUNTER_RESERVE_GIB} GiB")
    else:
        print("GPU counter coverage: COMPLETE")
    print(f"GPU capacity: {snapshot.gpu_capacity_gib:.2f} GiB")
    print(f"Free physical RAM: {snapshot.free_ram_gib:.2f} GiB")
    print(
        "Selected GPU dedicated memory usage: "
        f"{snapshot.dedicated_gpu_used_gib:.2f} GiB"
    )
    print(f"Active models: {snapshot.active_models}")

    for model in MODEL_ESTIMATES:
        decision = evaluate_admission(model, snapshot)

        print(json.dumps(decision, indent=2))

    print("New inference requests: 0")


if __name__ == "__main__":
    try:
        main()
    except ResourceAdmissionError as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(2)
