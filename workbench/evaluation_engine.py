"""Checkpoint-driven local model evaluation."""

import json
import math
import time
import urllib.request

from pathlib import Path

from workbench.evaluation_catalog import verify_catalog
from workbench.evaluation_coding import (
    supports_coding_case,
    build_coding_prompt,
    coding_candidate_metadata,
)
from workbench.evaluation_checkpoint import (
    checkpoint_summary,
    claim_next_job,
    finish_job,
    initialize_checkpoint,
    read_job_results,
    recover_interrupted_jobs,
    skip_unsupported_thinking_jobs,
)
from workbench.repository_model_profiles import PRIMARY_MODEL
from workbench.resource_admission import (
    MODEL_ESTIMATES,
    ResourceAdmissionError,
    generate_guarded_profile_local,
)


ENGINE_VERSION = "1.0.0"

NUM_CTX = 8192
NUM_PREDICT = 2048

OLLAMA_URL = "http://127.0.0.1:11434"


def supports_benchmark_model(model):
    # Diagnostic-only profiles do not authorize benchmark workloads.
    return model in MODEL_ESTIMATES


def local_identity(model):
    """Read installed model identity without downloading anything."""

    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({})
    )

    def get(path):
        with opener.open(
            OLLAMA_URL + path,
            timeout=30,
        ) as response:
            return json.load(response)

    version = get("/api/version")["version"]

    matches = [
        item for item in get("/api/tags")["models"]
        if item.get("name") == model
    ]

    if len(matches) != 1 or not matches[0].get("digest"):
        raise RuntimeError(f"Model identity unavailable: {model}")

    return {
        "model": model,
        "digest": matches[0]["digest"],
        "ollama_version": version,
    }


def run_prompt_jobs(
    root,
    catalog,
    plan,
    checkpoint,
    *,
    max_jobs=1,
    time_budget_minutes=None,
    coding_only=False,
    coding_case=None,
    workload_registry=None,
    tokenizer_qualification=None,
    include_thinking=False,
    thinking_only=False,
    thinking_registry=None,
    identity=local_identity,
    generate=generate_guarded_profile_local,
):
    """Execute supported prompt jobs and persist every result."""

    if type(include_thinking) is not bool or type(thinking_only) is not bool:
        raise ValueError("Invalid thinking execution selector.")
    thinking_enabled = (
        include_thinking or thinking_only or thinking_registry is not None
    )
    if thinking_enabled and plan["profile"] != "full":
        raise ValueError("Thinking comparison requires the Full profile.")
    if thinking_only and coding_only:
        raise ValueError("Thinking-only and coding-only are incompatible.")

    if type(max_jobs) is not int or max_jobs < 1:
        raise ValueError("max_jobs must be a positive integer.")

    if time_budget_minutes is not None:
        if (
            not math.isfinite(time_budget_minutes)
            or time_budget_minutes <= 0
        ):
            raise ValueError("Invalid time budget.")

    if coding_case is not None:
        if not coding_only or not supports_coding_case(coding_case):
            raise ValueError("Invalid coding case selection.")

        if not any(
            job["case_id"] == coding_case
            for job in plan["jobs"]
        ):
            raise ValueError("Coding case not included in profile.")

    model = plan["model"]

    dynamic_profile = None
    dynamic_profile_sha256 = None

    if workload_registry is not None:
        if supports_benchmark_model(model):
            raise ValueError("Use the existing model resource profile.")

        from workbench.evaluation_dynamic_admission import (
            resolve_profile,
            generate_dynamic,
        )
        from workbench.evaluation_workload_profiles import digest_json

        record = resolve_profile(workload_registry, model)
        dynamic_profile = record["profile"]
        dynamic_profile_sha256 = digest_json(dynamic_profile)

    elif not supports_benchmark_model(model):
        raise ValueError(
            f"No supported benchmark resource profile: {model}"
        )

    root = Path(root).resolve()

    verify_catalog(root, catalog)

    if tokenizer_qualification is not None and dynamic_profile is None:
        raise ValueError("Tokenizer qualification requires a dynamic profile.")

    model_identity = identity(model)

    tokenizer_binding = None

    if tokenizer_qualification is not None:
        from workbench.evaluation_tokenizer import qualification_binding

        tokenizer_binding = qualification_binding(
            tokenizer_qualification,
            model,
            model_identity,
        )

    if (
        dynamic_profile is not None
        and dynamic_profile["model_identity"] != model_identity
    ):
        raise ValueError("Dynamic profile identity mismatch.")

    thinking_policy = None
    if thinking_enabled:
        from workbench.evaluation_thinking import resolve_thinking_policy
        thinking_policy = resolve_thinking_policy(
            model, model_identity, thinking_registry
        )

    execution_plan = {
        **plan,
        "execution_engine": ENGINE_VERSION,
        "model_identity": model_identity,
        "execution_settings": {
            "temperature": 0,
            "seed": 42,
            "num_ctx": NUM_CTX,
            "num_predict": NUM_PREDICT,
            "keep_alive": 0,
        },
    }

    if dynamic_profile is not None:
        execution_plan["execution_settings"][
            "workload_profile_sha256"
        ] = dynamic_profile_sha256

    if tokenizer_binding is not None:
        execution_plan["execution_settings"][
            "tokenizer_binding"
        ] = tokenizer_binding

    if thinking_policy is not None:
        execution_plan["execution_settings"]["thinking_policy"] = thinking_policy

    created = initialize_checkpoint(
        checkpoint,
        execution_plan,
    )

    skipped_this_run = 0
    if thinking_policy is not None and not thinking_policy["supports_thinking"]:
        skipped_this_run = skip_unsupported_thinking_jobs(checkpoint, model_identity)

    cases = {
        case["id"]: case
        for case in catalog["cases"]
    }

    eligible = {
        job["job_id"]
        for job in plan["jobs"]
        if (
            (
                job["thinking"]
                and thinking_policy is not None
                and thinking_policy["supports_thinking"]
            )
            or (not job["thinking"] and not thinking_only)
        )
        and (
            (
                coding_only
                and job["kind"] == "coding"
                and supports_coding_case(job["case_id"])
                and (
                    coding_case is None
                    or job["case_id"] == coding_case
                )
            )
            or (
                not coding_only
                and job["kind"] == "prompt"
            )
        )
    }

    started = time.monotonic()
    executions = 0
    stop_reason = "job_limit"
    error = None

    while executions < max_jobs:
        if (
            time_budget_minutes is not None
            and time.monotonic() - started
            >= time_budget_minutes * 60
        ):
            stop_reason = "time_budget"
            break

        if identity(model) != model_identity:
            raise RuntimeError("Model or Ollama identity changed.")

        job = claim_next_job(
            checkpoint,
            eligible_job_ids=eligible,
        )

        if job is None:
            stop_reason = "no_supported_pending_jobs"
            break

        job_id = job["job_id"]

        try:
            verify_catalog(root, catalog)

            case = cases[job["case_id"]]

            if job["kind"] == "coding":
                prompt = build_coding_prompt(root, case)
            else:
                if len(case["files"]) != 1:
                    raise RuntimeError("Invalid prompt fixture.")

                prompt_path = (
                    root / case["files"][0]["path"]
                ).resolve()

                if not prompt_path.is_relative_to(root):
                    raise RuntimeError("Prompt outside repository.")

                prompt = prompt_path.read_text(encoding="utf-8")

            generation_started = time.monotonic()

            if job["thinking"]:
                from workbench.evaluation_dynamic_admission import generate_dynamic as generate_thinking
                response = generate_thinking(
                    thinking_registry,
                    thinking_policy["workload_profile_sha256"],
                    model,
                    prompt,
                    num_ctx=NUM_CTX,
                    num_predict=NUM_PREDICT,
                    thinking=True,
                )
            elif dynamic_profile is not None:
                response = generate_dynamic(
                    workload_registry,
                    dynamic_profile_sha256,
                    model,
                    prompt,
                    num_ctx=NUM_CTX,
                    num_predict=NUM_PREDICT,
                    **(
                        {
                            "tokenizer_qualification":
                                tokenizer_qualification,
                            "expected_tokenizer_binding":
                                tokenizer_binding,
                        }
                        if tokenizer_qualification is not None
                        else {}
                    ),
                )
            else:
                response = generate(
                    model,
                    prompt,
                    num_ctx=NUM_CTX,
                    num_predict=NUM_PREDICT,
                )

            if (
                response.get("done") is not True
                or not isinstance(response.get("response"), str)
            ):
                raise RuntimeError("Invalid generation response.")

            result = {
                "model": model,
                "model_identity": model_identity,
                "job": job,
                "answer_complete": (
                    response.get("done_reason") == "stop"
                    and bool(response["response"].strip())
                ),
                "quality_status": "manual_review_required",
                "client_duration_seconds": round(
                    time.monotonic() - generation_started,
                    3,
                ),
                "response": response,
            }

            if job["thinking"]:
                result.update({
                    "thinking_requested": True,
                    "thinking_observed": bool(response.get("thinking", "").strip()),
                    "workload_profile_sha256": thinking_policy["workload_profile_sha256"],
                    "resource_profile_source": "workload_registry",
                    "input_budget_method": thinking_policy["input_budget_method"],
                })
            elif dynamic_profile is not None:
                result["workload_profile_sha256"] = (
                    dynamic_profile_sha256
                )
                result["resource_profile_source"] = (
                    "workload_registry"
                )

            if job["kind"] == "coding":
                result.update(
                    coding_candidate_metadata(
                        response, job["case_id"]
                    )
                )

            finish_job(
                checkpoint,
                job_id,
                result,
                status="completed",
            )

            executions += 1

        except ResourceAdmissionError as exc:
            recover_interrupted_jobs(
                checkpoint,
                confirmed_idle=True,
            )

            stop_reason = "resource_blocked"
            error = str(exc)
            break

        except Exception as exc:
            finish_job(
                checkpoint,
                job_id,
                {
                    "model": model,
                    "job": job,
                    "error": str(exc),
                },
                status="failed",
            )

            stop_reason = "execution_failed"
            error = str(exc)
            break

    return {
        "model": model,
        "profile": plan["profile"],
        "checkpoint": str(checkpoint),
        "checkpoint_created": created,
        "executions_completed_this_run": executions,
        **(
            {"thinking_jobs_skipped_this_run": skipped_this_run}
            if thinking_policy is not None else {}
        ),
        "stop_reason": stop_reason,
        "error": error,
        "progress": checkpoint_summary(checkpoint),
        "jobs": [
            {
                "job_id": item["job_id"],
                "status": item["status"],
                "attempts": item["attempts"],
            }
            for item in read_job_results(checkpoint)
        ],
        "duration_seconds": round(
            time.monotonic() - started,
            3,
        ),
        "cloud_api_requests": 0,
    }
