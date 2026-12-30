"""Explicit registry-backed local benchmark generation."""

from workbench.calibration_bootstrap import request_local_generation
from workbench.evaluation_workload_profiles import (
    digest_json,
    evaluate_profile,
    read_registry,
)
from workbench.model_metadata import collect_metadata
from workbench.model_resource_estimator import verify_metadata
from workbench.resource_admission import (
    ResourceAdmissionError,
    read_snapshot,
)


def resolve_profile(registry_path, model, *, thinking=False):
    if type(thinking) is not bool:
        raise ValueError("Invalid thinking mode.")
    registry = read_registry(registry_path)

    matches = [
        record for record in registry["records"]
        if record["profile"]["model"] == model
    ]

    if len(matches) != 1:
        raise ValueError(f"No unique workload profile: {model}")

    record = matches[0]
    profile = record["profile"]

    if (
        profile["qualification"] != "benchmark_workload_candidate"
        or profile["production_authorized"] is not False
        or profile["thinking"] is not thinking
    ):
        raise ValueError("Invalid benchmark profile qualification.")

    return record


def generate_dynamic(
    registry_path,
    expected_profile_sha256,
    model,
    prompt,
    *,
    num_ctx,
    num_predict,
    tokenizer_qualification=None,
    expected_tokenizer_binding=None,
    thinking=False,
):
    """Check current identity and resources before local inference."""

    try:
        if type(thinking) is not bool:
            raise ValueError("Invalid thinking mode.")
        if thinking and (
            tokenizer_qualification is not None
            or expected_tokenizer_binding is not None
        ):
            raise ValueError("Thinking-on tokenizer qualification unavailable.")

        record = resolve_profile(
            registry_path, model, **({"thinking": True} if thinking else {})
        )
        profile = record["profile"]
        if profile["thinking"] is not thinking:
            raise ValueError("Workload mode mismatch.")

        if digest_json(profile) != expected_profile_sha256:
            raise ValueError("Workload profile changed.")

        if (
            num_ctx != profile["context"]
            or num_predict != profile["generation_limit"]
        ):
            raise ValueError("Unqualified workload parameters.")

        # Conservative input bound for the initial execution pathway.
        # This is not a replacement for a model-specific tokenizer.
        if (
            expected_tokenizer_binding is not None
            and tokenizer_qualification is None
        ):
            raise ValueError("Tokenizer binding requires qualification.")

        token_measurement = None

        if tokenizer_qualification is not None:
            from workbench.evaluation_tokenizer import (
                measure_token_input,
                TOKEN_MARGIN,
            )

            token_measurement = measure_token_input(
                tokenizer_qualification,
                model,
                profile,
                prompt,
            )

            if expected_tokenizer_binding is not None:
                if set(expected_tokenizer_binding) != {
                    "qualification_sha256",
                    "tokenizer_sha256",
                    "gguf_sha256",
                }:
                    raise ValueError("Invalid tokenizer binding.")

                if any(
                    token_measurement.get(key) != value
                    for key, value in expected_tokenizer_binding.items()
                ):
                    raise ValueError("Checkpoint tokenizer binding changed.")

            count = token_measurement["tokens"]

            if type(count) is not int or count <= 0:
                raise ValueError("Invalid measured token count.")

            input_bound = count + TOKEN_MARGIN

        else:
            input_bound = len(prompt.encode("utf-8")) + 256

        if input_bound > profile["prompt_tokens"]:
            raise ValueError(
                "Prompt exceeds calibrated input allowance."
            )

        if input_bound + num_predict > num_ctx:
            raise ValueError(
                "Prompt and generation exceed qualified context."
            )

        metadata = collect_metadata(models=[model])
        fixture = verify_metadata(metadata)[0]

        identity = {
            "model": model,
            "digest": fixture["digest"],
            "ollama_version": metadata["ollama_version"],
        }

        if metadata["metadata_sha256"] != (
            record["evidence"]["admission"]["metadata_sha256"]
        ):
            raise ValueError("Model metadata changed.")

        if "completion" not in fixture["capabilities"]:
            raise ValueError("Model completion capability unavailable.")
        if thinking and "thinking" not in fixture["capabilities"]:
            raise ValueError("Model thinking capability unavailable.")

        snapshot = read_snapshot()

        previous_coverage = max(
            len(item.get("missing_gpu_identities", ()))
            for item in record["evidence"]["samples"]
        )

        if len(snapshot.missing_gpu_identities) > previous_coverage:
            raise ValueError("GPU counter coverage has degraded.")

        decision = evaluate_profile(
            profile,
            identity,
            snapshot,
            num_ctx,
            num_predict,
        )

        if not decision["resource_ready"]:
            raise ValueError("; ".join(decision["reasons"]))

    except Exception as error:
        raise ResourceAdmissionError(
            f"Dynamic benchmark generation blocked: {error}"
        ) from error

    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "keep_alive": 0,
        "options": {
            "temperature": 0,
            "seed": 42,
            "num_ctx": num_ctx,
            "num_predict": num_predict,
        },
    }

    if "thinking" in fixture["capabilities"]:
        payload["think"] = thinking

    result = request_local_generation(payload)

    tokens = result.get("eval_count")

    if type(tokens) is not int or not 0 <= tokens <= num_predict:
        raise RuntimeError("Unexpected generated token count.")

    if thinking:
        actual = result.get("prompt_eval_count")
        if type(actual) is not int or not 0 < actual <= input_bound:
            raise RuntimeError("Thinking prompt token budget exceeded or unknown.")
        if actual + tokens > num_ctx:
            raise RuntimeError("Thinking context budget exceeded.")
        if not isinstance(result.get("thinking", ""), str):
            raise RuntimeError("Invalid thinking output.")

    if token_measurement is not None:
        actual = result.get("prompt_eval_count")

        if (
            type(actual) is not int
            or actual != token_measurement["tokens"]
        ):
            raise RuntimeError(
                f"Tokenizer/Ollama input mismatch: "
                f"expected {token_measurement['tokens']}, "
                f"actual {actual}"
            )

        result = {
            **result,
            "input_token_measurement": {
                **token_measurement,
                "ollama_prompt_tokens": actual,
                "exact_match": True,
            },
        }

    return result
