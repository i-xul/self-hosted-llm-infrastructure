"""Local-first model routing based on acceptance test results."""

from collections.abc import Callable, Sequence
from typing import Any


def route_models(
    *,
    models: Sequence[str],
    evaluate: Callable[[str], dict[str, Any]],
    baseline_passed: int,
    total_tests: int,
    max_attempts: int = 3,
) -> dict[str, Any]:
    """Evaluate models sequentially and retain the best safe result."""

    if isinstance(models, str):
        raise ValueError("Models must be a sequence of model names.")

    if not models or len(set(models)) != len(models):
        raise ValueError("Model sequence must be non-empty and unique.")

    if any(not isinstance(model, str) or not model.strip() for model in models):
        raise ValueError("Invalid model name.")

    if type(total_tests) is not int or total_tests < 1:
        raise ValueError("Invalid test count.")

    if (
        type(baseline_passed) is not int
        or not 0 <= baseline_passed <= total_tests
    ):
        raise ValueError("Invalid baseline score.")

    if type(max_attempts) is not int or max_attempts < 1:
        raise ValueError("Invalid attempt limit.")

    attempts = []
    best_model = None
    best_passed = baseline_passed
    best_attempt = None
    accepted = baseline_passed == total_tests
    stop_reason = "baseline_accepted" if accepted else "models_exhausted"

    if not accepted:
        for index, model in enumerate(models[:max_attempts], start=1):
            result = evaluate(model)

            if not isinstance(result, dict):
                raise ValueError("Invalid evaluation result.")

            status = result.get("status")
            passed = result.get("repaired_passed")
            regressions = result.get("regressed_tests", [])

            if status not in {
                "accepted",
                "rejected",
                "invalid_candidate",
                "evaluation_error",
                "review_required",
            }:
                raise ValueError("Unknown evaluation status.")

            if not isinstance(regressions, list):
                raise ValueError("Invalid regression information.")

            if status in {"accepted", "rejected"}:
                if type(passed) is not int or not 0 <= passed <= total_tests:
                    raise ValueError("Invalid acceptance score.")

                if (
                    result.get("accepted") is not (passed == total_tests)
                    or (status == "accepted") != (passed == total_tests)
                ):
                    raise ValueError("Acceptance status mismatch.")

                if status == "accepted" and regressions:
                    raise ValueError("Accepted result contains regressions.")

            elif passed is not None or result.get("accepted") is not None:
                raise ValueError("Unevaluated result contains a test score.")

            attempt = {
                "attempt": index,
                "model": model,
                "status": status,
                "passed": passed,
                "regressed_tests": regressions,
                "evaluation": result,
            }

            attempts.append(attempt)

            if status in {"evaluation_error", "review_required"}:
                stop_reason = status
                break

            if (
                passed is not None
                and passed > best_passed
                and not regressions
            ):
                best_model = model
                best_passed = passed
                best_attempt = index

            if status == "accepted":
                accepted = True
                stop_reason = "accepted"
                break

        else:
            if len(models) > max_attempts:
                stop_reason = "attempt_limit"

    return {
        "accepted": accepted,
        "baseline_passed": baseline_passed,
        "best_model": best_model,
        "best_passed": best_passed,
        "best_attempt": best_attempt,
        "attempts": attempts,
        "attempt_count": len(attempts),
        "model_switches": max(0, len(attempts) - 1),
        "stop_reason": stop_reason,
        "escalation_required": (
            not accepted and stop_reason not in {"evaluation_error", "review_required"}
        ),
    }
