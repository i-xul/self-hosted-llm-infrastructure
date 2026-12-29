"""Resource preflight and calibration for unified model evaluation."""

import json

from pathlib import Path

from workbench.model_metadata import collect_metadata

from workbench.model_resource_estimator import verify_metadata

from workbench.calibration_registry import (
    read_registry,
    validate_evidence,
    register_calibrations,
)

from workbench.calibration_admission import (
    evaluate_calibration_admission,
)

from workbench.measured_profile_admission import (
    evaluate_measured_admission,
)

from workbench.model_calibration import run_calibration

from workbench.evaluation_engine import (
    NUM_CTX,
    NUM_PREDICT,
    PRIMARY_MODEL,
    supports_benchmark_model,
)

from workbench.resource_admission import (
    MODEL_ESTIMATES,
    read_snapshot,
)


RESOURCE_INTEGRATION_VERSION = "1.0.0"


def verify_local_metadata(metadata, model):
    """Verify the selected model against fresh local metadata."""

    expected = [
        item for item in verify_metadata(metadata)
        if item["name"] == model
    ]

    if len(expected) != 1:
        raise ValueError("Selected model missing from metadata.")

    fresh = collect_metadata(models=[model])

    if (
        verify_metadata(fresh) != expected
        or fresh["ollama_version"] != metadata["ollama_version"]
    ):
        raise RuntimeError("Selected model metadata changed.")

    return {
        "model": model,
        "digest": expected[0]["digest"],
        "ollama_version": fresh["ollama_version"],
    }


def check_evaluation_resources(
    metadata,
    registry,
    model,
):
    """Evaluate benchmark readiness without starting inference."""

    identity = verify_local_metadata(metadata, model)
    records = read_registry(registry)
    snapshot = read_snapshot()

    diagnostic = evaluate_measured_admission(
        metadata,
        records,
        model,
        snapshot,
        identity,
        context=4096,
        generation_limit=64,
    )

    benchmark = evaluate_measured_admission(
        metadata,
        records,
        model,
        snapshot,
        identity,
        context=NUM_CTX,
        generation_limit=NUM_PREDICT,
    )

    if model in MODEL_ESTIMATES:
        calibration = {
            "source": "predefined",
            "admitted": diagnostic["existing_profile_admitted"],
        }

    else:
        calibration = evaluate_calibration_admission(
            metadata,
            model,
            snapshot,
            identity,
        )

    engine_supported = supports_benchmark_model(model)

    resource_ready = (
        benchmark["existing_profile_admitted"] is True
        if model in MODEL_ESTIMATES
        else False
    )

    benchmark_ready = engine_supported and resource_ready

    return {
        "resource_integration_version": RESOURCE_INTEGRATION_VERSION,
        "model": model,
        "model_identity": identity,
        "resource_check_only": True,
        "benchmark_context": NUM_CTX,
        "benchmark_generation_limit": NUM_PREDICT,
        "benchmark_engine_supported": engine_supported,
        "benchmark_resource_ready": resource_ready,
        "benchmark_ready": benchmark_ready,
        "diagnostic_decision": diagnostic,
        "benchmark_decision": benchmark,
        "calibration_decision": calibration,
        "generation_authorized": False,
        "generation_requests": 0,
        "cloud_api_requests": 0,
    }


def calibrate_evaluation_model(
    metadata,
    registry,
    model,
    output,
):
    """Execute one explicitly requested calibration and register evidence."""

    registry = Path(registry)
    output = Path(output)

    if output.exists():
        raise FileExistsError(output)

    verify_local_metadata(metadata, model)

    if read_snapshot().active_models:
        raise RuntimeError("Competing loaded models detected.")

    result = run_calibration(
        metadata,
        model,
        4096,
        bootstrap=model not in MODEL_ESTIMATES,
    )

    output.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with output.open("x", encoding="utf-8") as file:
        json.dump(
            result,
            file,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )

        file.write(chr(10))

    evidence = validate_evidence(result, metadata)

    imported = register_calibrations(
        registry,
        [result],
        metadata,
    )

    return {
        "resource_integration_version": RESOURCE_INTEGRATION_VERSION,
        "model": model,
        "status": result["status"],
        "calibration_run_id": evidence["run_id"],
        "calibration_result": str(output),
        "measurements": result.get("measurements"),
        "registry_import": imported,
        "production_profile_admitted": False,
        "benchmark_execution_started": False,
        "cloud_api_requests": 0,
    }
