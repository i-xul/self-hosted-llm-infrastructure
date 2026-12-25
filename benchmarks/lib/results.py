#!/usr/bin/env python3
#
# ----------------------------------------------------------------------
# Self-Hosted LLM Infrastructure
# ----------------------------------------------------------------------
#
# Author: H A (i-xul)
# Repository: https://github.com/i-xul/self-hosted-llm-infrastructure
#
# File: benchmarks/lib/results.py
# Created: 2026-08-05
# Version: v1.0.0
#
# Purpose:
# Normalizes individual Ollama results and builds repeated-run and
# all-prompts benchmark summary records.
#
# Workflow:
# 1. Build one normalized benchmark record.
# 2. Calculate aggregate metric statistics.
# 3. Build one-prompt repeated-run summaries.
# 4. Build all-prompts master summaries.
#
# ----------------------------------------------------------------------

"""Benchmark result normalization and summary generation."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .metrics import (
    calculate_tokens_per_second,
    nanoseconds_to_seconds,
    summarize_numeric_values,
)

# =============================================================================
# Fixed benchmark parameters
# =============================================================================

CONTEXT_SIZE = 4096
TEMPERATURE = 0
SEED = 42


def optional_nanoseconds_to_seconds(
    value: int | float | None,
) -> float | None:
    """Convert nanoseconds to seconds while preserving missing values."""

    if value is None:
        return None

    return round(nanoseconds_to_seconds(value), 3)


# =============================================================================
# Individual result normalization
# =============================================================================

def build_result_record(
    *,
    result: dict[str, Any],
    prompt_name: str,
    prompt_text: str,
    model: str,
    think_enabled: bool,
    run_type: str,
    run_number: int,
    total_runs: int,
    batch_timestamp: str,
    environment: dict[str, Any],
    resources: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Build one normalized benchmark result record.
    """

    tokens_per_second = calculate_tokens_per_second(result)

    record = {
        "benchmark_timestamp": datetime.now().astimezone().isoformat(),
        "batch_timestamp": batch_timestamp,
        "run_number": run_number,
        "total_runs": total_runs,
        "prompt_name": prompt_name,
        "model": model,
        "think_enabled": think_enabled,
        "run_type": run_type,
        "context_size": CONTEXT_SIZE,
        "temperature": TEMPERATURE,
        "seed": SEED,
        "environment": environment,
        "resources": resources,
        "prompt": prompt_text,
        "response": result.get("response", ""),
        "thinking": result.get("thinking", ""),
        "done_reason": result.get("done_reason"),
        "metrics": {
            "total_duration_seconds": optional_nanoseconds_to_seconds(
                result.get("total_duration")
            ),
            "load_duration_seconds": optional_nanoseconds_to_seconds(
                result.get("load_duration")
            ),
            "prompt_eval_count": result.get("prompt_eval_count"),
            "prompt_eval_duration_seconds": optional_nanoseconds_to_seconds(
                result.get("prompt_eval_duration")
            ),
            "eval_count": result.get("eval_count"),
            "eval_duration_seconds": optional_nanoseconds_to_seconds(
                result.get("eval_duration")
            ),
            "tokens_per_second": (
                round(tokens_per_second, 2)
                if tokens_per_second is not None
                else None
            ),
        },
    }


    record["benchmark_mode"] = "native"
    record["inference_engine"] = environment.get("inference_engine", "ollama")
    if "llama_cpp_metadata" in result:
        record["llama_cpp_metadata"] = result["llama_cpp_metadata"]

    controlled = result.get("controlled_metadata")
    if controlled is not None:
        record["benchmark_mode"] = "controlled"
        record["controlled_metadata"] = controlled
        record["metrics"]["client_duration_seconds"] = optional_nanoseconds_to_seconds(
            controlled.get("client_duration_ns")
        )
        raw = result.get("response") or ""
        thinking = result.get("thinking") or ""
        response = raw.strip()
        record["raw_response"] = raw
        record["raw_thinking"] = thinking
        unclosed = False

        if response.startswith("<think>"):
            body = response[len("<think>"):]
            if "</think>" in body:
                reasoning, response = body.split("</think>", 1)
            else:
                reasoning, response = body, ""
                unclosed = True
            thinking = "\n".join(part for part in (thinking, reasoning.strip()) if part)
        elif think_enabled and not thinking and "</think>" in response:
            thinking, response = response.split("</think>", 1)

        record["thinking"] = thinking.strip()
        record["response"] = response.strip()
        reason = str(result.get("done_reason") or "").lower()
        truncated = bool((result.get("llama_cpp_metadata") or {}).get("truncated"))
        if reason in ("length", "limit", "max_tokens", "context_length") or truncated:
            status = "generation_limit"
        elif unclosed:
            status = "unfinished_thinking"
        elif not record["response"]:
            status = "empty_answer"
        elif not result.get("done") or reason not in ("stop", "eos", "word", "eog", "end_turn"):
            status = "unknown_completion"
        else:
            status = "complete"
        record["completion_status"] = status
        record["answer_complete"] = status == "complete"

    return record


# =============================================================================
# Shared aggregate statistics
# =============================================================================

def _build_statistics(
    records: list[dict[str, Any]],
) -> dict[str, dict[str, float | None]]:
    """
    Build aggregate metric statistics from normalized benchmark records.
    """

    metrics = [record["metrics"] for record in records]

    return {
        "total_duration_seconds": summarize_numeric_values(
            [metric["total_duration_seconds"] for metric in metrics]
        ),
        "load_duration_seconds": summarize_numeric_values(
            [metric["load_duration_seconds"] for metric in metrics]
        ),
        "generated_tokens": summarize_numeric_values(
            [metric["eval_count"] for metric in metrics]
        ),
        "generation_duration_seconds": summarize_numeric_values(
            [metric["eval_duration_seconds"] for metric in metrics]
        ),
        "tokens_per_second": summarize_numeric_values(
            [metric["tokens_per_second"] for metric in metrics]
        ),
    }


def _build_resource_statistics_for_records(
    records: list[dict[str, Any]],
) -> dict[str, dict[str, float | None]]:
    """
    Build aggregate RAM and inference-GPU VRAM statistics for a set of runs.

    Missing resource measurements are ignored so benchmark summaries can
    still be generated if resource monitoring was unavailable for one or
    more individual runs.
    """

    system_memory_peaks: list[float | None] = []
    system_memory_peak_deltas: list[float | None] = []
    inference_gpu_peaks: list[float | None] = []
    inference_gpu_peak_deltas: list[float | None] = []

    for record in records:
        resources = record.get("resources")

        if not resources:
            continue

        system_memory = resources.get("system_memory")
        if system_memory:
            system_memory_peaks.append(system_memory.get("peak_gib"))
            system_memory_peak_deltas.append(
                system_memory.get("peak_delta_gib")
            )

        inference_gpu = resources.get("inference_gpu")
        if inference_gpu:
            inference_gpu_peaks.append(inference_gpu.get("peak_gib"))
            inference_gpu_peak_deltas.append(
                inference_gpu.get("peak_delta_gib")
            )

    return {
        "system_memory_peak_gib": summarize_numeric_values(
            system_memory_peaks
        ),
        "system_memory_peak_delta_gib": summarize_numeric_values(
            system_memory_peak_deltas
        ),
        "inference_gpu_peak_gib": summarize_numeric_values(
            inference_gpu_peaks
        ),
        "inference_gpu_peak_delta_gib": summarize_numeric_values(
            inference_gpu_peak_deltas
        ),
    }


def _build_resource_statistics(
    records: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Build separate resource statistics for cold and warm benchmark runs.
    """

    cold_records = [
        record for record in records if record.get("run_type") == "cold"
    ]
    warm_records = [
        record for record in records if record.get("run_type") == "warm"
    ]

    return {
        "cold": _build_resource_statistics_for_records(cold_records),
        "warm": _build_resource_statistics_for_records(warm_records),
    }


# =============================================================================
# Prompt-level repeated-run summaries
# =============================================================================

def build_summary_record(
    records: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Build aggregate statistics for one repeated prompt batch.
    """

    if not records:
        raise ValueError("Cannot build a summary without benchmark records.")

    first = records[0]

    summary = {
        "summary_timestamp": datetime.now().astimezone().isoformat(),
        "batch_timestamp": first["batch_timestamp"],
        "model": first["model"],
        "prompt_name": first["prompt_name"],
        "think_enabled": first["think_enabled"],
        "context_size": first["context_size"],
        "temperature": first["temperature"],
        "seed": first["seed"],
        "environment": first["environment"],
        "run_count": len(records),
        "cold_run_count": sum(
            record["run_type"] == "cold" for record in records
        ),
        "warm_run_count": sum(
            record["run_type"] == "warm" for record in records
        ),
        "statistics": _build_statistics(records),
        "resource_statistics": _build_resource_statistics(records),
        "runs": [
            {
                "run_number": record["run_number"],
                "run_type": record["run_type"],
                "total_duration_seconds": record["metrics"][
                    "total_duration_seconds"
                ],
                "load_duration_seconds": record["metrics"][
                    "load_duration_seconds"
                ],
                "generated_tokens": record["metrics"]["eval_count"],
                "generation_duration_seconds": record["metrics"][
                    "eval_duration_seconds"
                ],
                "tokens_per_second": record["metrics"]["tokens_per_second"],
            }
            for record in records
        ],
    }


    _add_mode_summary(summary, records)
    for row, record in zip(summary["runs"], records):
        if record.get("benchmark_mode") == "controlled":
            row["completion_status"] = record["completion_status"]
            row["client_duration_seconds"] = record["metrics"]["client_duration_seconds"]
            row["prompt_sha256"] = record["controlled_metadata"]["prompt_sha256"]
    return summary


def _add_mode_summary(summary, records):
    first = records[0]
    summary["benchmark_mode"] = first.get("benchmark_mode", "native")
    summary["inference_engine"] = first.get("inference_engine", "ollama")
    if summary["benchmark_mode"] == "controlled":
        complete = sum(record["answer_complete"] for record in records)
        summary["complete_answer_count"] = complete
        summary["incomplete_answer_count"] = len(records) - complete
        summary["statistics"]["client_duration_seconds"] = summarize_numeric_values(
            [record["metrics"]["client_duration_seconds"] for record in records]
        )


# =============================================================================
# All-prompts master summaries
# =============================================================================

def build_master_summary_record(
    *,
    records: list[dict[str, Any]],
    prompt_summaries: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Build aggregate statistics across every selected benchmark prompt.
    """

    if not records or not prompt_summaries:
        raise ValueError(
            "Cannot build a master summary without benchmark records."
        )

    first = records[0]

    summary = {
        "summary_timestamp": datetime.now().astimezone().isoformat(),
        "batch_timestamp": first["batch_timestamp"],
        "model": first["model"],
        "think_enabled": first["think_enabled"],
        "context_size": first["context_size"],
        "temperature": first["temperature"],
        "seed": first["seed"],
        "environment": first["environment"],
        "prompt_count": len(prompt_summaries),
        "total_run_count": len(records),
        "cold_run_count": sum(
            record["run_type"] == "cold" for record in records
        ),
        "warm_run_count": sum(
            record["run_type"] == "warm" for record in records
        ),
        "statistics": _build_statistics(records),
        "prompts": [
            {
                "prompt_name": summary["prompt_name"],
                "run_count": summary["run_count"],
                "cold_run_count": summary["cold_run_count"],
                "warm_run_count": summary["warm_run_count"],
                "mean_total_duration_seconds": summary["statistics"][
                    "total_duration_seconds"
                ]["mean"],
                "median_total_duration_seconds": summary["statistics"][
                    "total_duration_seconds"
                ]["median"],
                "mean_generated_tokens": summary["statistics"][
                    "generated_tokens"
                ]["mean"],
                "mean_tokens_per_second": summary["statistics"][
                    "tokens_per_second"
                ]["mean"],
            }
            for summary in prompt_summaries
        ],
    }

    _add_mode_summary(summary, records)
    return summary
