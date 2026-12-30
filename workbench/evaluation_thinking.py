"""Explicit thinking-mode qualification for local Full evaluations."""

import argparse
import json
from pathlib import Path

from workbench.model_metadata import collect_metadata
from workbench.model_resource_estimator import verify_metadata


def resolve_thinking_policy(model, identity, registry_path=None):
    """Pin installed capability and an independently measured thinking profile."""
    metadata = collect_metadata(models=[model])
    fixtures = verify_metadata(metadata)
    if len(fixtures) != 1:
        raise ValueError("Unexpected thinking metadata inventory.")
    fixture = fixtures[0]
    if identity != {
        "model": fixture["name"],
        "digest": fixture["digest"],
        "ollama_version": metadata["ollama_version"],
    }:
        raise ValueError("Thinking capability identity changed.")
    supported = fixture.get("supports_thinking")
    if type(supported) is not bool:
        raise ValueError("Thinking capability unknown.")
    capabilities = fixture.get("capabilities") or ()
    if supported != ("thinking" in capabilities):
        raise ValueError("Inconsistent thinking capability evidence.")
    if "completion" not in capabilities:
        raise ValueError("Completion capability unavailable.")

    policy = {
        "version": 1,
        "supports_thinking": supported,
        "metadata_sha256": metadata["metadata_sha256"],
        "workload_profile_sha256": None,
        "input_budget_method": None,
    }
    if not supported:
        if registry_path is not None:
            raise ValueError("Thinking registry supplied for unsupported model.")
        return policy

    if registry_path is None:
        raise ValueError("Thinking-on workload calibration registry required.")
    from workbench.evaluation_dynamic_admission import resolve_profile
    from workbench.evaluation_workload_profiles import digest_json
    from workbench.evaluation_engine import NUM_CTX, NUM_PREDICT

    record = resolve_profile(registry_path, model, thinking=True)
    profile = record["profile"]
    if (
        profile["model_identity"] != identity
        or profile["thinking"] is not True
        or profile["context"] != NUM_CTX
        or profile["generation_limit"] != NUM_PREDICT
        or record["evidence"]["admission"]["metadata_sha256"]
        != metadata["metadata_sha256"]
    ):
        raise ValueError("Thinking calibration binding mismatch.")
    policy["workload_profile_sha256"] = digest_json(profile)
    policy["input_budget_method"] = "conservative_utf8_plus_256"
    return policy


def calibrate(model, output):
    """Create one separate thinking-only workload registry after measurement."""
    from workbench.evaluation_workload_calibration import run_workload_calibration
    from workbench.evaluation_workload_profiles import build_registry

    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    report = run_workload_calibration(model, thinking=True)
    (output / "calibration.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False),
        encoding="utf-8",
    )
    if report["status"] != "measurement_completed":
        return {"status": report["status"], "reasons": report.get("reasons", []),
                "registry_created": False}
    registry = build_registry([(report, report["model_identity"])])
    path = output / "registry.json"
    path.write_text(json.dumps(registry, indent=2, allow_nan=False), encoding="utf-8")
    return {"status": "measurement_completed", "registry_created": True,
            "registry": str(path), "profile": registry["records"][0]["profile"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--calibrate", action="store_true", required=True,
                        help="Run one bounded local thinking workload calibration.")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = calibrate(args.model, args.output)
    print(json.dumps(result, indent=2))
    return 0 if result["registry_created"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
