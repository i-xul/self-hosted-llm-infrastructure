#!/usr/bin/env python3
#
# ----------------------------------------------------------------------
# Self-Hosted LLM Infrastructure
# ----------------------------------------------------------------------
#
# Author: H A (i-xul)
# Repository: https://github.com/i-xul/self-hosted-llm-infrastructure
#
# File: benchmarks/lib/environment.py
# Created: 2026-08-05
# Version: v1.0.0
#
# Purpose:
# Collects operating-system, Python, Ollama, and model metadata for
# reproducible benchmark reports.
#
# Workflow:
# 1. Read local operating-system and Python information.
# 2. Query Ollama version information.
# 3. Query installed model metadata.
# 4. Normalize the collected environment record.
#
# ----------------------------------------------------------------------

"""Collect benchmark environment and model metadata."""

from __future__ import annotations

import platform
import sys
from typing import Any

from .api import get_model_details, get_ollama_version


# =============================================================================
# Environment metadata collection
# =============================================================================

def collect_environment_metadata(
    *,
    generate_api_url: str,
    model: str,
    timeout: int,
) -> dict[str, Any]:
    """
    Collect stable software, operating-system, and model metadata.

    The returned object is embedded in benchmark result and summary reports.
    """

    version_data = get_ollama_version(
        generate_api_url=generate_api_url,
        timeout=timeout,
    )

    model_data = get_model_details(
        generate_api_url=generate_api_url,
        model=model,
        timeout=timeout,
    )

    details = model_data.get("details", {})
    model_info = model_data.get("model_info", {})

    context_length = None

    for key, value in model_info.items():
        if key.endswith(".context_length"):
            context_length = value
            break

    return {
        "operating_system": platform.platform(),
        "python_version": sys.version.split()[0],
        "python_implementation": platform.python_implementation(),
        "machine_architecture": platform.machine(),
        "ollama_version": version_data.get("version"),
        "model": {
            "name": model,
            "format": details.get("format"),
            "family": details.get("family"),
            "families": details.get("families", []),
            "parameter_size": details.get("parameter_size"),
            "quantization_level": details.get("quantization_level"),
            "context_length": context_length,
        },
    }


def collect_llama_cpp_environment_metadata(
    *,
    api_url: str,
    model: str,
    timeout: int,
    strict_selection: bool = False,
) -> dict[str, Any]:
    """Collect system and llama.cpp server metadata."""

    import json
    import urllib.error
    import urllib.request
    from urllib.parse import urlsplit, urlunsplit

    parsed_url = urlsplit(api_url)

    if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
        raise ValueError("Invalid llama.cpp API URL.")

    base_url = urlunsplit(
        (parsed_url.scheme, parsed_url.netloc, "", "", "")
    )

    request = urllib.request.Request(
        f"{base_url}/v1/models",
        headers={"Accept": "application/json"},
    )

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            model_data = json.load(response)

    except urllib.error.HTTPError as error:
        raise RuntimeError(
            f"llama.cpp returned HTTP {error.code}."
        ) from error

    except urllib.error.URLError as error:
        raise RuntimeError(
            f"Could not connect to llama.cpp at {base_url}."
        ) from error

    models = model_data.get("data", [])

    if not models:
        raise RuntimeError("llama.cpp returned no model metadata.")

    selected_model = next(
        (
            item
            for item in models
            if item.get("id") == model
            or item.get("id", "").endswith(model)
        ),
        models[0],
    )

    if strict_selection:
        if len(models) != 1:
            raise ValueError("Controlled mode requires a single loaded llama.cpp model.")
        actual_id = str(models[0].get("id", ""))
        actual_name = actual_id.replace(chr(92), "/").rsplit("/", 1)[-1]
        if actual_id != model and actual_name.lower() != model.lower():
            raise ValueError(f"Unexpected loaded llama.cpp model: {actual_id}")
        selected_model = models[0]

    metadata = selected_model.get("meta") or {}

    return {
        "operating_system": platform.platform(),
        "python_version": sys.version.split()[0],
        "python_implementation": platform.python_implementation(),
        "machine_architecture": platform.machine(),
        "inference_engine": "llama.cpp",
        "ollama_version": None,
        "llama_cpp_version": None,
        "model": {
            "name": model,
            "format": "GGUF",
            "family": None,
            "families": [],
            "parameter_size": (
                f"{metadata['n_params'] / 1_000_000_000:.2f}B"
                if isinstance(metadata.get("n_params"), (int, float))
                else None
            ),
            "quantization_level": metadata.get("ftype"),
            "context_length": metadata.get("n_ctx"),
        },
        "llama_cpp_model_metadata": metadata,
        "llama_cpp_model_id": selected_model.get("id"),
    }
