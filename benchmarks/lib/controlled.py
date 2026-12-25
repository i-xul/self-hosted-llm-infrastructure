"""Controlled Qwen3 benchmark API adapters."""

from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.request
from typing import Any

from .chatml import build_qwen3_chatml_prompt


DEFAULT_OLLAMA_RAW_URL = "http://127.0.0.1:11434/api/generate"
DEFAULT_LLAMA_CPP_RAW_URL = "http://127.0.0.1:8081/completion"

CONTEXT_SIZE = 4096
MAX_TOKENS = 4096
TEMPERATURE = 0
SEED = 42

STOP_TOKENS = (
    "<|im_start|>",
    "<|im_end|>",
)


def sampling_parameters() -> dict[str, Any]:
    """Return a fresh dictionary of shared sampling parameters."""
    return {
        "temperature": TEMPERATURE,
        "seed": SEED,
        "top_k": 20,
        "top_p": 0.95,
        "min_p": 0.0,
        "repeat_penalty": 1.0,
        "presence_penalty": 0.0,
        "frequency_penalty": 0.0,
        "stop": list(STOP_TOKENS),
    }


def build_ollama_raw_payload(
    *,
    model: str,
    formatted_prompt: str,
) -> dict[str, Any]:
    """Build an Ollama request without native chat templating."""
    return {
        "model": model,
        "prompt": formatted_prompt,
        "stream": False,
        "raw": True,
        "options": {
            **sampling_parameters(),
            "num_ctx": CONTEXT_SIZE,
            "num_predict": MAX_TOKENS,
        },
    }


def build_llama_cpp_raw_payload(
    *,
    formatted_prompt: str,
) -> dict[str, Any]:
    """Build a llama.cpp native completion request."""
    return {
        "prompt": formatted_prompt,
        "stream": False,
        "cache_prompt": False,
        "n_predict": MAX_TOKENS,
        **sampling_parameters(),
    }


def _post_json(
    *,
    api_url: str,
    payload: dict[str, Any],
    timeout: int,
) -> tuple[dict[str, Any], int]:
    """Return the response and client-observed duration in nanoseconds."""
    request = urllib.request.Request(
        api_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    started = time.perf_counter_ns()

    try:
        with urllib.request.urlopen(
            request,
            timeout=timeout,
        ) as response:
            data = json.load(response)

    except urllib.error.HTTPError as error:
        details = error.read().decode(
            "utf-8",
            errors="replace",
        )
        raise RuntimeError(
            f"HTTP {error.code} from {api_url}: {details}"
        ) from error

    except urllib.error.URLError as error:
        raise RuntimeError(
            f"Could not connect to {api_url}."
        ) from error

    elapsed = time.perf_counter_ns() - started

    if not isinstance(data, dict):
        raise RuntimeError("API response is not a JSON object.")

    if data.get("error"):
        raise RuntimeError(str(data["error"]))

    return data, elapsed


def _milliseconds_to_nanoseconds(
    value: int | float | None,
) -> int | None:
    if value is None:
        return None

    return round(float(value) * 1_000_000)


def normalize_llama_cpp_raw(
    data: dict[str, Any],
    *,
    model: str,
) -> dict[str, Any]:
    """Normalize native completion metrics without inventing values."""
    if data.get("stop") is not True:
        raise RuntimeError(
            "llama.cpp did not return a completed response."
        )

    if "content" not in data:
        raise RuntimeError(
            "llama.cpp response is missing content."
        )

    timings = data.get("timings") or {}

    return {
        "model": data.get("model", model),
        "response": data["content"],
        "thinking": "",
        "done": True,
        "done_reason": data.get("stop_type"),
        "total_duration": None,
        "load_duration": None,
        "prompt_eval_count": timings.get("prompt_n"),
        "prompt_eval_duration": _milliseconds_to_nanoseconds(
            timings.get("prompt_ms")
        ),
        "eval_count": timings.get(
            "predicted_n",
            data.get("tokens_predicted"),
        ),
        "eval_duration": _milliseconds_to_nanoseconds(
            timings.get("predicted_ms")
        ),
        "llama_cpp_metadata": {
            "tokens_evaluated": data.get("tokens_evaluated"),
            "tokens_cached": data.get("tokens_cached"),
            "timings": timings,
            "truncated": data.get("truncated"),
            "generation_settings": data.get(
                "generation_settings"
            ),
        },
    }


def call_controlled(
    *,
    engine: str,
    api_url: str,
    model: str,
    prompt: str,
    think_enabled: bool,
    timeout: int,
) -> dict[str, Any]:
    """Send an identical formatted Qwen3 prompt to either engine."""
    if engine not in ("ollama", "llama.cpp"):
        raise ValueError(f"Unsupported engine: {engine}")

    formatted_prompt = build_qwen3_chatml_prompt(
        prompt,
        think_enabled=think_enabled,
    )

    if engine == "ollama":
        payload = build_ollama_raw_payload(
            model=model,
            formatted_prompt=formatted_prompt,
        )
    else:
        payload = build_llama_cpp_raw_payload(
            formatted_prompt=formatted_prompt,
        )

    data, elapsed = _post_json(
        api_url=api_url,
        payload=payload,
        timeout=timeout,
    )

    if engine == "ollama":
        if data.get("done") is not True:
            raise RuntimeError(
                "Ollama did not return a completed response."
            )

        if "response" not in data:
            raise RuntimeError(
                "Ollama response is missing generated content."
            )

        result = dict(data)
    else:
        result = normalize_llama_cpp_raw(
            data,
            model=model,
        )

    result["controlled_metadata"] = {
        "benchmark_mode": "controlled",
        "engine": engine,
        "template": "qwen3-chatml",
        "formatted_prompt": formatted_prompt,
        "prompt_sha256": hashlib.sha256(
            formatted_prompt.encode("utf-8")
        ).hexdigest(),
        "prompt_bytes": len(
            formatted_prompt.encode("utf-8")
        ),
        "client_duration_ns": elapsed,
        "requested_parameters": sampling_parameters(),
        "requested_context_size": CONTEXT_SIZE,
        "requested_max_tokens": MAX_TOKENS,
        "thinking_requested": think_enabled,
        "cache_prompt_requested": (
            False if engine == "llama.cpp" else None
        ),
    }

    return result
