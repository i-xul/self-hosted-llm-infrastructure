#!/usr/bin/env python3
#
# ----------------------------------------------------------------------
# Self-Hosted LLM Infrastructure
# ----------------------------------------------------------------------
#
# Author: H A (i-xul)
# Repository: https://github.com/i-xul/self-hosted-llm-infrastructure
#
# File: benchmarks/benchmark_runner.py
# Created: 2026-08-02
# Version: v1.0.0
#
# Purpose:
# Runs repeatable benchmark prompts against a local Ollama model and
# stores detailed JSON and Markdown reports.
#
# Workflow:
# 1. Parse and validate command-line arguments.
# 2. Collect environment and model metadata.
# 3. Select one prompt or every available prompt.
# 4. Run one or more benchmark executions.
# 5. Write individual, repeated, and master summary reports.
#
# ----------------------------------------------------------------------

"""Command-line entry point for the local LLM benchmark runner."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from lib.api import DEFAULT_API_URL, call_ollama, detect_run_type
from lib.controlled import (
    DEFAULT_OLLAMA_RAW_URL,
    DEFAULT_LLAMA_CPP_RAW_URL,
    call_controlled,
)
from lib.llama_cpp import DEFAULT_LLAMA_CPP_API_URL, call_llama_cpp
from lib.environment import (
    collect_environment_metadata,
    collect_llama_cpp_environment_metadata,
)
from lib.prompts import list_prompt_paths, read_prompt, resolve_prompt_path
from lib.resources import ResourceSampler
from lib.reports import (
    write_json_result,
    write_markdown_result,
    write_master_summary_json,
    write_master_summary_markdown,
    write_summary_json,
    write_summary_markdown,
)
from lib.results import (
    build_master_summary_record,
    build_result_record,
    build_summary_record,
)
from lib.utils import RESULTS_DIR, safe_path_component

# =============================================================================
# Default runtime configuration
# =============================================================================

DEFAULT_MODEL = "qwen3:8b"
DEFAULT_LLAMA_CPP_MODEL = "Qwen3-8B-Q4_K_M.gguf"


def resolve_engine_configuration(
    args: argparse.Namespace,
) -> tuple[str, str]:
    """Resolve the model name and API endpoint for the selected engine."""

    if args.engine == "llama.cpp":
        model = (
            DEFAULT_LLAMA_CPP_MODEL
            if args.model == DEFAULT_MODEL
            else args.model
        )

        api_url = args.api_url or DEFAULT_LLAMA_CPP_API_URL

    else:
        model = args.model
        api_url = args.api_url or DEFAULT_API_URL

    if getattr(args, "mode", "native") == "controlled":
        default_url = (
            DEFAULT_LLAMA_CPP_RAW_URL
            if args.engine == "llama.cpp"
            else DEFAULT_OLLAMA_RAW_URL
        )
        api_url = args.api_url or default_url

    return model, api_url


def get_engine_results_dir(
    *,
    engine: str,
    model: str,
    mode: str = "native",
) -> Path:
    """Keep controlled results separate from native benchmarks."""

    if engine not in ("ollama", "llama.cpp"):
        raise ValueError(f"Unsupported inference engine: {engine}")
    if mode == "controlled":
        name = model[:-5] if model.lower().endswith(".gguf") else model
        return RESULTS_DIR / "controlled" / engine / safe_path_component(name)
    if mode != "native":
        raise ValueError(f"Unsupported benchmark mode: {mode}")

    if engine == "ollama":
        return RESULTS_DIR / safe_path_component(model)

    if engine == "llama.cpp":
        model_name = model[:-5] if model.lower().endswith(".gguf") else model

        return (
            RESULTS_DIR
            / "llama.cpp"
            / safe_path_component(model_name)
        )

    raise ValueError(f"Unsupported inference engine: {engine}")


# =============================================================================
# Command-line argument handling
# =============================================================================

def parse_arguments() -> argparse.Namespace:
    """
    Parse benchmark runner command-line arguments.

    The user may run either one named prompt or every prompt with --all.
    """

    parser = argparse.ArgumentParser(
        description="Run benchmark prompts against a local Ollama or llama.cpp model.",
    )

    parser.add_argument(
        "prompt",
        nargs="?",
        help="Prompt filename or name, for example finnish or finnish.md.",
    )

    parser.add_argument(
        "--all",
        action="store_true",
        dest="run_all",
        help="Run every Markdown prompt in the prompts directory.",
    )

    parser.add_argument(
        "--engine",
        choices=("ollama", "llama.cpp"),
        default="ollama",
        help="Inference engine. Default: ollama",
    )

    parser.add_argument(
        "--mode",
        choices=("native", "controlled"),
        default="native",
        help="Native API or controlled Qwen3 ChatML benchmark. Default: native",
    )

    parser.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help="Model name. Default: qwen3:8b (Ollama) or Qwen3-8B-Q4_K_M.gguf (llama.cpp)",
    )

    parser.add_argument(
        "--think",
        choices=("on", "off"),
        default="off",
        help="Enable or disable model reasoning. Default: off",
    )

    parser.add_argument(
        "--repeat",
        type=int,
        default=1,
        help="Number of runs for each prompt. Default: 1",
    )

    parser.add_argument(
        "--api-url",
        default=None,
        help="Inference engine API endpoint. Defaults depend on the selected engine.",
    )

    parser.add_argument(
        "--timeout",
        type=int,
        default=600,
        help="HTTP request timeout in seconds. Default: 600",
    )

    return parser.parse_args()


def validate_arguments(args: argparse.Namespace) -> None:
    """
    Validate argument values and mutually exclusive prompt-selection modes.
    """

    if getattr(args, "mode", "native") == "controlled" and args.run_all:
        raise ValueError("Controlled mode currently requires one named prompt.")

    if args.repeat < 1:
        raise ValueError("--repeat must be at least 1.")

    if args.run_all and args.prompt:
        raise ValueError("Use either a prompt name or --all, not both.")

    if not args.run_all and not args.prompt:
        raise ValueError("Provide a prompt name or use --all.")


def select_prompt_paths(args: argparse.Namespace) -> list[Path]:
    """
    Return the selected prompt path or every available prompt path.
    """

    if args.run_all:
        prompt_paths = list_prompt_paths()

        if not prompt_paths:
            raise FileNotFoundError("No Markdown prompt files were found.")

        return prompt_paths

    return [resolve_prompt_path(args.prompt)]


# =============================================================================
# Single benchmark execution
# =============================================================================

def run_single_benchmark(
    *,
    engine: str,
    mode: str = "native",
    prompt_name: str,
    prompt_text: str,
    model: str,
    think_enabled: bool,
    api_url: str,
    timeout: int,
    run_number: int,
    total_runs: int,
    batch_timestamp: str,
    environment: dict[str, Any],
) -> dict[str, Any]:
    """
    Execute one benchmark request and write its individual result files.
    """

    if engine == "llama.cpp":
        # The running llama-server already has the model loaded.
        # Model startup and cold-load time are not measured here.
        run_type = "warm"
    else:
        run_type = detect_run_type(
            generate_api_url=api_url,
            model=model,
            timeout=timeout,
        )

    print()
    print(f"Run {run_number}/{total_runs}")
    print(f"Benchmark mode: {mode}")
    print(f"Model: {model}")
    print(f"Prompt: {prompt_name}")
    print(f"Thinking: {'on' if think_enabled else 'off'}")
    print(f"Run type: {run_type}")
    print("Running benchmark...")

    resource_sampler = ResourceSampler()
    resource_data: dict[str, Any] | None = None
    resource_monitoring_started = False

    try:
        resource_sampler.start()
        resource_monitoring_started = True
    except Exception as error:
        print(f"Warning: resource monitoring could not be started: {error}")

    try:
        if mode == "controlled":
            result = call_controlled(
                engine=engine,
                api_url=api_url,
                model=model,
                prompt=prompt_text,
                think_enabled=think_enabled,
                timeout=timeout,
            )
        elif engine == "llama.cpp":
            result = call_llama_cpp(
                api_url=api_url,
                model=model,
                prompt=prompt_text,
                think_enabled=think_enabled,
                timeout=timeout,
            )
        else:
            result = call_ollama(
                api_url=api_url,
                model=model,
                prompt=prompt_text,
                think_enabled=think_enabled,
                timeout=timeout,
            )
    finally:
        if resource_monitoring_started:
            try:
                resource_data = resource_sampler.stop()
            except Exception as error:
                print(f"Warning: resource monitoring failed: {error}")

    record = build_result_record(
        result=result,
        prompt_name=prompt_name,
        prompt_text=prompt_text,
        model=model,
        think_enabled=think_enabled,
        run_type=run_type,
        run_number=run_number,
        total_runs=total_runs,
        batch_timestamp=batch_timestamp,
        environment=environment,
        resources=resource_data,
    )

    model_dir = get_engine_results_dir(
        engine=engine,
        mode=mode,
        model=model,
    )
    model_dir.mkdir(parents=True, exist_ok=True)

    think_label = "on" if think_enabled else "off"

    output_base = model_dir / (
        f"{batch_timestamp}_{Path(prompt_name).stem}_"
        f"think-{think_label}_{run_type}_run-{run_number}"
    )

    json_path = write_json_result(record, output_base)
    markdown_path = write_markdown_result(record, output_base)

    metrics = record["metrics"]

    print("Benchmark completed.")
    print(f"Run type: {run_type}")
    total_duration = metrics["total_duration_seconds"]

    if total_duration is None:
        print("Total duration: N/A")
    else:
        print(f"Total duration: {total_duration} s")
    if mode == "controlled":
        print(f"Client duration: {metrics['client_duration_seconds']} s")
        print(f"Completion status: {record['completion_status']}")
    print(f"Generated tokens: {metrics['eval_count']}")
    print(f"Generation speed: {metrics['tokens_per_second']} tokens/s")
    print(f"JSON result: {json_path}")
    print(f"Markdown result: {markdown_path}")

    return record


# =============================================================================
# Prompt batch execution
# =============================================================================

def run_prompt_batch(
    *,
    engine: str,
    mode: str = "native",
    prompt_path: Path,
    model: str,
    think_enabled: bool,
    repeat: int,
    api_url: str,
    timeout: int,
    batch_timestamp: str,
    environment: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """
    Run all requested repetitions for one benchmark prompt.

    Repeated batches also produce prompt-level JSON and Markdown summaries.
    """

    prompt_text = read_prompt(prompt_path)
    records: list[dict[str, Any]] = []

    print()
    print("=" * 72)
    print(f"Prompt batch: {prompt_path.name}")
    print("=" * 72)

    for run_number in range(1, repeat + 1):
        record = run_single_benchmark(
            engine=engine,
            mode=mode,
            prompt_name=prompt_path.name,
            prompt_text=prompt_text,
            model=model,
            think_enabled=think_enabled,
            api_url=api_url,
            timeout=timeout,
            run_number=run_number,
            total_runs=repeat,
            batch_timestamp=batch_timestamp,
            environment=environment,
        )
        records.append(record)

    summary = build_summary_record(records)

    if repeat > 1:
        model_dir = get_engine_results_dir(
            engine=engine,
            mode=mode,
            model=model,
        )
        think_label = "on" if think_enabled else "off"

        summary_base = model_dir / (
            f"{batch_timestamp}_{prompt_path.stem}_"
            f"think-{think_label}_repeat-{repeat}_summary"
        )

        write_summary_json(summary, summary_base)
        write_summary_markdown(summary, summary_base)

    return records, summary


# =============================================================================
# Main application workflow
# =============================================================================

def main() -> int:
    """
    Run selected benchmarks and generate all requested reports.
    """

    args = parse_arguments()

    try:
        validate_arguments(args)

        prompt_paths = select_prompt_paths(args)
        batch_timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        think_enabled = args.think == "on"

        model, api_url = resolve_engine_configuration(args)

        if args.mode == "controlled":
            expected = DEFAULT_LLAMA_CPP_MODEL if args.engine == "llama.cpp" else DEFAULT_MODEL
            if model != expected:
                raise ValueError(f"Controlled mode currently supports {expected} only.")

        if args.engine == "llama.cpp":
            environment = collect_llama_cpp_environment_metadata(
                api_url=api_url,
                model=model,
                timeout=args.timeout,
                strict_selection=args.mode == "controlled",
            )
        else:
            environment = collect_environment_metadata(
                generate_api_url=api_url,
                model=model,
                timeout=args.timeout,
            )

        environment["inference_engine"] = args.engine
        if args.mode == "controlled":
            meta = environment["model"]
            if args.engine == "llama.cpp":
                if meta["context_length"] != 4096 or meta["quantization_level"] != "Q4_K - Medium":
                    raise ValueError("Controlled llama.cpp requires 4096 context and Q4_K_M.")
            elif meta["family"] != "qwen3" or meta["quantization_level"] != "Q4_K_M":
                raise ValueError("Controlled Ollama requires Qwen3 Q4_K_M.")

        print("Environment metadata collected.")
        print(f"Python: {environment['python_version']}")
        print(f"Inference engine: {args.engine}")

        if args.engine == "ollama":
            print(f"Ollama: {environment['ollama_version']}")
        else:
            print(
                "llama.cpp model: "
                f"{environment['model']['name']}"
            )
        print(
            "Model: "
            f"{environment['model']['parameter_size']} "
            f"{environment['model']['quantization_level']}"
        )

        all_records: list[dict[str, Any]] = []
        prompt_summaries: list[dict[str, Any]] = []

        for prompt_path in prompt_paths:
            records, summary = run_prompt_batch(
                engine=args.engine,
                mode=args.mode,
                prompt_path=prompt_path,
                model=model,
                think_enabled=think_enabled,
                repeat=args.repeat,
                api_url=api_url,
                timeout=args.timeout,
                batch_timestamp=batch_timestamp,
                environment=environment,
            )

            all_records.extend(records)
            prompt_summaries.append(summary)

        if args.run_all:
            master_summary = build_master_summary_record(
                records=all_records,
                prompt_summaries=prompt_summaries,
            )

            model_dir = get_engine_results_dir(
                engine=args.engine,
                mode=args.mode,
                model=model,
            )
            think_label = "on" if think_enabled else "off"

            master_base = model_dir / (
                f"{batch_timestamp}_all-prompts_"
                f"think-{think_label}_repeat-{args.repeat}_master-summary"
            )

            write_master_summary_json(master_summary, master_base)
            write_master_summary_markdown(master_summary, master_base)

        return 0

    except (
        FileNotFoundError,
        ValueError,
        RuntimeError,
        json.JSONDecodeError,
    ) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
