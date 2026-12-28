"""Benchmark-informed local repository model profiles."""

import json
import urllib.request


PRIMARY_MODEL = "qwen3.6:27b-q4_K_M"

ROUTING_PROFILES = {
    "quality": (
        PRIMARY_MODEL,
    ),
    "quality-fallback": (
        PRIMARY_MODEL,
        "devstral-small-2:24b",
        "qwen3-coder:30b-a3b-q4_K_M",
    ),
    "experimental-32b": (
        "qwen2.5-coder:32b-instruct-q4_K_M",
    ),
}

GENERATION_TIMEOUT_SECONDS = 3600


def select_models(profile=None, explicit=None):
    """Resolve an explicit model list or a named routing profile."""
    if profile is not None:
        if explicit:
            raise ValueError("Profile and explicit models cannot be combined.")

        if profile not in ROUTING_PROFILES:
            raise ValueError(f"Unknown routing profile: {profile}")

        return list(ROUTING_PROFILES[profile])

    if not explicit:
        raise ValueError("No models selected.")

    return list(explicit)


def generate_profile_local(
    model,
    prompt,
    *,
    num_ctx=4096,
    num_predict=2048,
    keep_alive=0,
):
    """Generate through the local Ollama endpoint only."""
    allowed = {
        name
        for models in ROUTING_PROFILES.values()
        for name in models
    }

    if model not in allowed:
        raise ValueError(f"Unsupported profile model: {model}")

    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "keep_alive": keep_alive,
        "options": {
            "temperature": 0,
            "seed": 42,
            "num_ctx": num_ctx,
            "num_predict": num_predict,
        },
    }

    if model == PRIMARY_MODEL:
        payload["think"] = False

    request = urllib.request.Request(
        "http://127.0.0.1:11434/api/generate",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    with urllib.request.urlopen(
        request,
        timeout=GENERATION_TIMEOUT_SECONDS,
    ) as response:
        result = json.load(response)

    if not result.get("done"):
        raise RuntimeError("Incomplete Ollama API response.")

    return result
