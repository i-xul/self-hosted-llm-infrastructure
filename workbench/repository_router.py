"""Route repository repairs using confirmed acceptance results."""

import hashlib

from workbench.model_router import route_models


def route_repository_repair(
    *,
    previous,
    candidate,
    baseline_total,
    fallback_models,
    generate,
):
    """Reuse a confirmed failed evaluation before switching models."""

    if (
        previous.get("status") != "unchanged_candidate_confirmed"
        or previous.get("previous_results_reproduced") is not True
        or previous.get("model_switch_recommended") is not True
        or previous.get("discovery_complete") is not True
        or previous.get("accepted") is not False
    ):
        raise ValueError("Previous failure has not been confirmed.")

    digest = hashlib.sha256(candidate).hexdigest()

    if digest != previous.get("candidate_sha256"):
        raise ValueError("Candidate identity mismatch.")

    if previous.get("original_tests_passed") != baseline_total:
        raise ValueError("Original repository tests contain regressions.")

    total = previous["candidate_tests_expected"]
    passed = previous["candidate_tests_passed"]
    results = previous["candidate_test_results"]

    if (
        type(total) is not int
        or type(passed) is not int
        or not 0 <= passed < total
        or previous["candidate_tests_discovered"] != total
        or len(results) != total
        or sum(value == "ok" for value in results.values()) != passed
    ):
        raise ValueError("Invalid cached acceptance result.")

    original_model = previous["model"]

    models = [original_model, *fallback_models]

    def evaluate(model):
        if model == original_model:
            return {
                "status": "rejected",
                "accepted": False,
                "repaired_passed": passed,
                "regressed_tests": [],
                "candidate_sha256": digest,
                "cached_evaluation": True,
                "candidate_executed": False,
                "generation_performed": False,
            }

        result = generate(model)

        if result.get("status") not in {
            "review_required",
            "invalid_candidate",
            "evaluation_error",
        }:
            raise ValueError("Unreviewed candidate cannot be accepted.")

        if result.get("candidate_executed") is not False:
            raise ValueError("Unexpected candidate execution.")

        return result

    return route_models(
        models=models,
        evaluate=evaluate,
        baseline_passed=passed,
        total_tests=total,
        max_attempts=len(models),
    )
