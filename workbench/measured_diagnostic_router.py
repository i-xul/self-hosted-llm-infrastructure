"""Opt-in routing for measured diagnostic workloads."""

from pathlib import Path

from workbench.calibration_registry import read_registry

from workbench.evaluation_engine import local_identity

from workbench.measured_profile_admission import (
    evaluate_measured_admission,
)

from workbench.model_calibration import run_calibration

from workbench.resource_admission import (
    MODEL_ESTIMATES,
    read_snapshot,
)


ROUTER_VERSION = "1.0.0"


def select_diagnostic_model(
    metadata,
    registry,
    models,
):
    """Select the first eligible measured-profile model."""

    if not models or len(models) != len(set(models)):
        raise ValueError("Invalid diagnostic model selection.")

    records = read_registry(registry)
    snapshot = read_snapshot()

    decisions = []

    for model in models:
        if model in MODEL_ESTIMATES:
            continue

        decision = evaluate_measured_admission(
            metadata,
            records,
            model,
            snapshot,
            local_identity(model),
            context=4096,
            generation_limit=64,
        )

        decisions.append(decision)

        if (
            decision["status"] == "diagnostic_candidate"
            and decision["would_admit_diagnostic"] is True
        ):
            return {
                "router_version": ROUTER_VERSION,
                "selected_model": model,
                "status": "selected",
                "decisions": decisions,
            }

    return {
        "router_version": ROUTER_VERSION,
        "selected_model": None,
        "status": "no_eligible_model",
        "decisions": decisions,
    }


def run_measured_diagnostic(
    metadata,
    registry,
    models,
    *,
    execute=False,
):
    """Route one bounded diagnostic calibration, only when authorized."""

    if type(execute) is not bool:
        raise ValueError("Explicit Boolean execution mode required.")

    registry = Path(registry)

    selection = select_diagnostic_model(
        metadata,
        registry,
        models,
    )

    result = {
        **selection,
        "execution_requested": execute,
        "execution_started": False,
        "production_profile_admitted": False,
        "cloud_api_requests": 0,
        "calibration_result": None,
    }

    model = selection["selected_model"]

    if not execute or model is None:
        return result

    result["execution_started"] = True

    result["calibration_result"] = run_calibration(
        metadata,
        model,
        4096,
        bootstrap=True,
        measured_registry=registry,
    )

    result["status"] = result["calibration_result"]["status"]

    return result
