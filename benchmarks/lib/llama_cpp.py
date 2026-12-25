
#!/usr/bin/env python3
#
# ----------------------------------------------------------------------
# Self-Hosted LLM Infrastructure
# ----------------------------------------------------------------------
#
# File: benchmarks/lib/llama_cpp.py
# Purpose: llama.cpp HTTP API adapter for local benchmarks.
#
# ----------------------------------------------------------------------

"""HTTP communication and result normalization for llama.cpp."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any


DEFAULT_LLAMA_CPP_API_URL = (
    "http://127.0.0.1:8081/v1/chat/completions"
)


def call_llama_cpp(
    *,
    api_url: str,
    model: str,
    prompt: str,
    think_enabled: bool,
    timeout: int,
) -> dict[str, Any]:
    """Run one non-streaming llama.cpp benchmark request."""

    payload = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": prompt,
            }
        ],
        "stream": False,
        "temperature": 0,
        "seed": 42,
        "max_tokens": 4096,
        "chat_template_kwargs": {
            "enable_thinking": think_enabled,
        },
    }

    request = urllib.request.Request(
        api_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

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
            f"llama.cpp returned HTTP {error.code}: {details}"
        ) from error

    except urllib.error.URLError as error:
        raise RuntimeError(
            f"Could not connect to llama.cpp at {api_url}."
        ) from error

    if not data.get("choices"):
        raise RuntimeError(
            "llama.cpp returned no completion choices."
        )

    choice = data["choices"][0]
    message = choice.get("message", {})
    timings = data.get("timings", {})
    usage = data.get("usage", {})

    predicted_tokens = timings.get(
        "predicted_n",
        usage.get("completion_tokens"),
    )

    prompt_tokens = usage.get("prompt_tokens")

    def milliseconds_to_nanoseconds(
        value: int | float | None,
    ) -> int | None:
        if value is None:
            return None
        return round(float(value) * 1_000_000)

    return {
        "model": data.get("model", model),
        "response": message.get("content") or "",
        "thinking": message.get("reasoning_content") or "",
        "done": choice.get("finish_reason") is not None,
        "done_reason": choice.get("finish_reason"),
        "total_duration": None,
        "load_duration": None,
        "prompt_eval_count": timings.get("prompt_n"),
        "prompt_eval_duration": milliseconds_to_nanoseconds(
            timings.get("prompt_ms")
        ),
        "eval_count": predicted_tokens,
        "eval_duration": milliseconds_to_nanoseconds(
            timings.get("predicted_ms")
        ),
        "llama_cpp_metadata": {
            "system_fingerprint": data.get(
                "system_fingerprint"
            ),
            "prompt_tokens_total": prompt_tokens,
            "prompt_tokens_cached": (
                usage.get("prompt_tokens_details") or {}
            ).get("cached_tokens"),
            "timings": timings,
        },
    }
