"""Collect local Ollama model metadata without inference."""

import argparse
import hashlib
import http.client
import json
import re

from datetime import datetime, timezone
from pathlib import Path


METADATA_VERSION = "1.0.0"

GIB = 1024 ** 3

DIGEST_PATTERN = re.compile(r"[0-9a-fA-F]{64}")


def local_request(endpoint, payload=None):
    """Use only the local Ollama server."""

    allowed = {
        "/api/version",
        "/api/tags",
        "/api/show",
    }

    if endpoint not in allowed:
        raise ValueError(f"Unsupported endpoint: {endpoint}")

    connection = http.client.HTTPConnection(
        "127.0.0.1",
        11434,
        timeout=30,
    )

    try:
        if payload is None:
            connection.request("GET", endpoint)
        else:
            connection.request(
                "POST",
                endpoint,
                body=json.dumps(payload).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                },
            )

        response = connection.getresponse()

        if response.status != 200:
            raise RuntimeError(
                f"Ollama {endpoint}: HTTP {response.status}"
            )

        result = json.loads(response.read())

        if not isinstance(result, dict):
            raise RuntimeError("Invalid Ollama API response.")

        return result

    finally:
        connection.close()


def positive_integer(value):
    """Return a known positive integer or None."""

    if type(value) is int and value > 0:
        return value

    return None


def normalize_digest(value):
    if not isinstance(value, str):
        raise ValueError("Missing model digest.")

    value = value.removeprefix("sha256:")

    if not DIGEST_PATTERN.fullmatch(value):
        raise ValueError("Invalid model digest.")

    return value.lower()


def inventory(request=local_request):
    """Return the installed local model inventory."""

    models = request("/api/tags").get("models")

    if not isinstance(models, list):
        raise RuntimeError("Invalid model inventory.")

    result = {}

    for model in models:
        name = model.get("name")

        if not isinstance(name, str) or not name.strip():
            raise ValueError("Invalid model name.")

        if name in result:
            raise RuntimeError(f"Duplicate model name: {name}")

        if (
            model.get("remote_host")
            or model.get("remote_model")
            or model.get("size", 0) <= 0
        ):
            continue

        size = positive_integer(model.get("size"))

        if size is None:
            raise ValueError(f"Invalid model size: {name}")

        result[name] = {
            "name": name,
            "digest": normalize_digest(model.get("digest")),
            "size_bytes": size,
            "details": model.get("details") or {},
        }

    return result


def numeric_metadata(value):
    """Preserve architecture-specific numeric values."""

    if type(value) is int and value > 0:
        return value

    if (
        isinstance(value, list)
        and value
        and all(type(item) is int and item >= 0 for item in value)
    ):
        return value

    return None


def normalize_model_metadata(entry, show):
    """Normalize metadata while preserving unknown values."""

    if show.get("remote_host") or show.get("remote_model"):
        raise ValueError("Remote models are not supported.")

    details = {
        **entry["details"],
        **(show.get("details") or {}),
    }

    info = show.get("model_info") or {}

    if not isinstance(info, dict):
        raise ValueError("Invalid model_info.")

    architecture = info.get("general.architecture")

    if not isinstance(architecture, str):
        architecture = None

    def architecture_value(key):
        if not architecture:
            return None

        return numeric_metadata(
            info.get(f"{architecture}.{key}")
        )

    capabilities = show.get("capabilities")

    if capabilities is not None:
        if (
            not isinstance(capabilities, list)
            or not all(
                isinstance(value, str)
                for value in capabilities
            )
        ):
            raise ValueError("Invalid model capabilities.")

        capabilities = sorted(set(capabilities))

    return {
        "name": entry["name"],
        "digest": entry["digest"],
        "size_bytes": entry["size_bytes"],
        "size_gib": round(entry["size_bytes"] / GIB, 4),
        "format": details.get("format"),
        "family": details.get("family"),
        "families": details.get("families"),
        "architecture": architecture,
        "parameter_size": details.get("parameter_size"),
        "parameter_count": positive_integer(
            info.get("general.parameter_count")
        ),
        "quantization": details.get("quantization_level"),
        "capabilities": capabilities,
        "supports_thinking": (
            "thinking" in capabilities
            if capabilities is not None
            else None
        ),
        "supports_tools": (
            "tools" in capabilities
            if capabilities is not None
            else None
        ),
        "context_length": architecture_value(
            "context_length"
        ),
        "block_count": architecture_value(
            "block_count"
        ),
        "embedding_length": architecture_value(
            "embedding_length"
        ),
        "attention_head_count": architecture_value(
            "attention.head_count"
        ),
        "attention_head_count_kv": architecture_value(
            "attention.head_count_kv"
        ),
        "attention_key_length": architecture_value(
            "attention.key_length"
        ),
        "attention_value_length": architecture_value(
            "attention.value_length"
        ),
        "sliding_window": architecture_value(
            "attention.sliding_window"
        ),
        "expert_count": architecture_value(
            "expert_count"
        ),
        "expert_used_count": architecture_value(
            "expert_used_count"
        ),
        "calibration_status": "metadata_only",
    }


def collect_metadata(models=None, request=local_request):
    """Collect and verify stable local model identities."""

    version = request("/api/version").get("version")

    if not isinstance(version, str) or not version:
        raise RuntimeError("Ollama version unavailable.")

    before = inventory(request)

    names = sorted(before) if models is None else list(models)

    if not names or len(names) != len(set(names)):
        raise ValueError("Invalid model selection.")

    collected = []

    for name in names:
        if name not in before:
            raise ValueError(f"Local model not installed: {name}")

        show = request(
            "/api/show",
            {"model": name},
        )

        collected.append(
            normalize_model_metadata(before[name], show)
        )

    after = inventory(request)

    for name in names:
        if before[name] != after.get(name):
            raise RuntimeError(
                f"Model identity changed during collection: {name}"
            )

    if request("/api/version").get("version") != version:
        raise RuntimeError("Ollama version changed.")

    digest = hashlib.sha256(
        json.dumps(
            collected,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")
    ).hexdigest()

    return {
        "metadata_version": METADATA_VERSION,
        "collected_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "backend": "ollama",
        "ollama_version": version,
        "model_count": len(collected),
        "metadata_sha256": digest,
        "models": collected,
        "generation_requests": 0,
        "cloud_api_requests": 0,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Collect local Ollama model metadata."
    )

    parser.add_argument(
        "--model",
        action="append",
        help="Collect one model. Repeat for multiple models.",
    )

    parser.add_argument(
        "--output",
        type=Path,
        required=True,
    )

    args = parser.parse_args()

    result = collect_metadata(args.model)

    args.output.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with args.output.open(
        "x",
        encoding="utf-8",
    ) as file:
        json.dump(
            result,
            file,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )

        file.write(chr(10))

    print(json.dumps({
        "ollama_version": result["ollama_version"],
        "model_count": result["model_count"],
        "metadata_sha256": result["metadata_sha256"],
        "output": str(args.output.resolve()),
        "generation_requests": 0,
        "cloud_api_requests": 0,
    }, indent=2))


if __name__ == "__main__":
    main()
