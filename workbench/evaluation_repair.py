"""Checkpoint-based, explicitly reviewed coding self-repair."""

import argparse
import hashlib
import json
import re
import time

from pathlib import Path

from workbench.coding_loop import extract_candidate, repair_prompt

from workbench.evaluation_catalog import build_plan, verify_catalog

from workbench.evaluation_checkpoint import (
    canonical_json,
    initialize_checkpoint,
    claim_next_job,
    finish_job,
    recover_interrupted_jobs,
)

from workbench.evaluation_coding import (
    read_fixture,
    expected_test_names,
    coding_candidate_metadata,
    supports_coding_case,
)

from workbench.evaluation_engine import (
    local_identity,
    supports_benchmark_model,
    NUM_CTX,
    NUM_PREDICT,
)

from workbench.evaluation_multifile import (
    CASE_ID,
    extract_multifile_candidate,
    format_bundle,
)

from workbench.evaluation_report import read_checkpoint

from workbench.resource_admission import (
    ResourceAdmissionError,
    generate_guarded_profile_local,
)


def digest_json(value):
    return hashlib.sha256(
        canonical_json(value).encode("utf-8")
    ).hexdigest()



def compact_test_feedback(evaluation):
    """Preserve test outcomes and concise failure diagnostics."""

    output = evaluation["output"]

    headers = list(re.finditer(
        r"^(?:FAIL|ERROR): (test_\w+)\s+\(",
        output,
        flags=re.MULTILINE,
    ))

    diagnostics = {}

    for index, match in enumerate(headers):
        end = (
            headers[index + 1].start()
            if index + 1 < len(headers)
            else len(output)
        )

        block = output[match.end():end]

        errors = re.findall(
            r"^[A-Za-z_][\w.]*(?:Error|Exception|Warning)"
            r"(?::[^\r\n]*)?$",
            block,
            flags=re.MULTILINE,
        )

        if errors:
            diagnostics[match.group(1)] = errors[-1][:240]

    lines = []

    for row in evaluation["test_results"]:
        name = row["test"]
        status = row["status"]

        line = f"{name}: {status}"

        if status != "ok" and name in diagnostics:
            line += " - " + diagnostics[name]

        lines.append(line)

    return chr(10).join(lines)


def prepare_repair(
    root,
    catalog,
    checkpoint,
    acceptance,
    *,
    compact_feedback=False,
):
    """Validate original candidate and acceptance evidence."""

    root = Path(root).resolve()

    verify_catalog(root, catalog)

    plan, plan_digest, records = read_checkpoint(checkpoint)

    expected_plan = build_plan(
        root, catalog, plan["model"], plan["profile"]
    )

    if any(plan.get(k) != v for k, v in expected_plan.items()):
        raise RuntimeError("Checkpoint plan mismatch.")

    profile_hash = plan.get(
        "execution_settings", {}
    ).get("workload_profile_sha256")

    if profile_hash is not None:
        if (
            supports_benchmark_model(plan["model"])
            or not isinstance(profile_hash, str)
            or len(profile_hash) != 64
        ):
            raise ValueError("Invalid dynamic repair profile.")

    elif not supports_benchmark_model(plan["model"]):
        raise ValueError("Unsupported repair model.")

    matches = [
        record for record in records
        if record["job_id"] == acceptance["job_id"]
    ]

    if len(matches) != 1:
        raise ValueError("Unknown repair target.")

    record = matches[0]
    job = record["job"]
    result = record["result"] or {}

    if (
        record["status"] != "completed"
        or job["kind"] != "coding"
        or not supports_coding_case(job["case_id"])
        or result.get("quality_status") != "review_required"
        or result.get("candidate_executed") is not False
        or result.get("job") != job
        or result.get("model_identity") != plan.get("model_identity")
    ):
        raise RuntimeError("Invalid original candidate.")

    if profile_hash is not None:
        if (
            result.get("workload_profile_sha256") != profile_hash
            or result.get("resource_profile_source")
            != "workload_registry"
        ):
            raise RuntimeError(
                "Original dynamic resource profile mismatch."
            )

    metadata = coding_candidate_metadata(
        result["response"], job["case_id"]
    )

    candidate_hash = metadata["candidate_sha256"]

    if (
        metadata["quality_status"] != "review_required"
        or candidate_hash != result["candidate_sha256"]
        or acceptance.get("candidate_sha256") != candidate_hash
        or acceptance.get("checkpoint_plan_sha256") != plan_digest
        or acceptance.get("model") != plan["model"]
        or acceptance.get("model_identity") != plan["model_identity"]
        or acceptance.get("candidate_executed") is not True
    ):
        raise RuntimeError("Acceptance evidence identity mismatch.")

    if job["case_id"] == CASE_ID:
        if metadata["source_sha256"] != result.get("source_sha256"):
            raise RuntimeError("Stored source manifest mismatch.")

    case = next(
        item for item in catalog["cases"]
        if item["id"] == job["case_id"]
    )

    test_source = read_fixture(root, case, "test_acceptance.py")

    test_hash = hashlib.sha256(test_source).hexdigest()

    if acceptance.get("acceptance_tests_sha256") != test_hash:
        raise RuntimeError("Acceptance fixture identity mismatch.")

    evaluation = acceptance["evaluation"]
    names = expected_test_names(test_source)
    rows = evaluation["test_results"]

    if (
        evaluation.get("candidate_sha256") != candidate_hash
        or sorted(row["test"] for row in rows) != sorted(names)
        or any(row["status"] not in {"ok", "FAIL", "ERROR"} for row in rows)
    ):
        raise RuntimeError("Invalid acceptance test results.")

    counts = {
        status: sum(row["status"] == status for row in rows)
        for status in ("ok", "FAIL", "ERROR")
    }

    if (
        evaluation["total_tests"] != len(names)
        or evaluation["passed"] != counts["ok"]
        or evaluation["failed"] != counts["FAIL"]
        or evaluation["errors"] != counts["ERROR"]
        or evaluation["accepted"] is not (counts["ok"] == len(names))
        or evaluation["exit_code"] != (0 if counts["ok"] == len(names) else 1)
    ):
        raise RuntimeError("Inconsistent acceptance counts.")

    parent = {
        "checkpoint": str(Path(checkpoint).resolve()),
        "source_model": plan["model"],
        "source_model_identity": plan["model_identity"],
        "checkpoint_plan_sha256": plan_digest,
        "job_id": job["job_id"],
        "candidate_sha256": candidate_hash,
        "acceptance_sha256": digest_json(acceptance),
        "passed": counts["ok"],
        "total_tests": len(names),
    }

    if evaluation["accepted"]:
        return {
            "status": "already_accepted",
            "plan": plan,
            "job": job,
            "parent": parent,
            "prompt": None,
        }

    feedback_mode = "full"

    if compact_feedback:
        evaluation = {
            **evaluation,
            "output": compact_test_feedback(evaluation),
        }

        feedback_mode = "compact"

    task = read_fixture(root, case, "task.md").decode("utf-8")

    if job["case_id"] == CASE_ID:
        sources, _, _, _ = extract_multifile_candidate(
            result["response"]
        )

        feedback = "\n".join(
            f"{row['test']}: {row['status']}"
            for row in rows
        )

        prompt = (
            "Repair both Python modules without losing working behavior.\n"
            "Return only complete source blocks using the same markers.\n"
            "Preserve exact filenames and public function signatures.\n\n"
            "REQUIREMENTS:\n"
            + task
            + "\n\nPREVIOUS SOURCE:\n"
            + format_bundle(sources)
            + "\n\nACCEPTANCE RESULTS:\n"
            + feedback
            + "\n\nTEST OUTPUT:\n"
            + evaluation["output"][-6000:]
        )

    else:
        source = extract_candidate(result["response"]).decode("utf-8")

        prompt = repair_prompt(task, source, evaluation)

    return {
        "status": "repair_required",
        "plan": plan,
        "job": job,
        "parent": parent,
        "prompt": prompt,
        "feedback_mode": feedback_mode,
    }


def run_self_repair(
    root,
    catalog,
    checkpoint,
    acceptance,
    repair_checkpoint,
    *,
    repair_model=None,
    workload_registry=None,
    tokenizer_qualification=None,
    identity=local_identity,
    generate=generate_guarded_profile_local,
):
    """Generate one local self-repair or cross-model repair."""

    prepared = prepare_repair(
        root, catalog, checkpoint, acceptance
    )

    if prepared["status"] == "already_accepted":
        return {
            "status": "already_accepted",
            "generation_started": False,
            "candidate_executed": False,
            "parent": prepared["parent"],
            "cloud_api_requests": 0,
        }

    repair_checkpoint = Path(repair_checkpoint)

    if repair_checkpoint.exists():
        raise FileExistsError(repair_checkpoint)

    original_plan = prepared["plan"]
    job = prepared["job"]
    source_model = original_plan["model"]

    model = (
        source_model
        if repair_model is None
        else repair_model
    )

    dynamic_profile_sha256 = original_plan[
        "execution_settings"
    ].get("workload_profile_sha256")

    if dynamic_profile_sha256 is not None:
        if workload_registry is None:
            raise ValueError(
                "Dynamic self-repair requires a workload registry."
            )

        if model != source_model:
            raise ValueError(
                "Dynamic cross-model repair is not enabled."
            )

        from workbench.evaluation_dynamic_admission import (
            resolve_profile,
            generate_dynamic,
        )

        from workbench.evaluation_workload_profiles import (
            digest_json as digest_workload_profile,
        )

        dynamic_profile = resolve_profile(
            workload_registry, model
        )["profile"]

        if (
            digest_workload_profile(dynamic_profile)
            != dynamic_profile_sha256
            or dynamic_profile["model_identity"]
            != original_plan["model_identity"]
        ):
            raise ValueError(
                "Dynamic self-repair profile identity mismatch."
            )

    else:
        if workload_registry is not None:
            raise ValueError(
                "Use the existing predefined repair profile."
            )

        if not supports_benchmark_model(model):
            raise ValueError(f"Unsupported repair model: {model}")

    if (
        tokenizer_qualification is not None
        and dynamic_profile_sha256 is None
    ):
        raise ValueError(
            "Tokenizer qualification requires a dynamic profile."
        )

    if (
        dynamic_profile_sha256 is not None
        and tokenizer_qualification is None
    ):
        full_bound = len(
            prepared["prompt"].encode("utf-8")
        ) + 256

        if full_bound > dynamic_profile["prompt_tokens"]:
            prepared = prepare_repair(
                root,
                catalog,
                checkpoint,
                acceptance,
                compact_feedback=True,
            )

    repair_kind = (
        "self_repair"
        if model == source_model
        else "cross_model_repair"
    )

    target_identity = identity(model)

    if target_identity.get("model") != model:
        raise RuntimeError("Unexpected repair model identity.")

    if model == source_model:
        plan = original_plan

        if target_identity != plan["model_identity"]:
            raise RuntimeError("Repair model identity changed.")

    else:
        plan = {
            **build_plan(
                root,
                catalog,
                model,
                original_plan["profile"],
            ),
            "execution_engine": original_plan["execution_engine"],
            "execution_settings": original_plan["execution_settings"],
            "model_identity": target_identity,
        }

        if job not in plan["jobs"]:
            raise RuntimeError(
                "Repair target job missing from target model plan."
            )

    initialize_checkpoint(repair_checkpoint, plan)

    claimed = claim_next_job(
        repair_checkpoint,
        eligible_job_ids={job["job_id"]},
    )

    if claimed != job:
        raise RuntimeError("Unexpected repair job.")

    started = time.monotonic()

    try:
        verify_catalog(Path(root), catalog)

        if dynamic_profile_sha256 is not None:
            response = generate_dynamic(
                workload_registry,
                dynamic_profile_sha256,
                model,
                prepared["prompt"],
                num_ctx=NUM_CTX,
                num_predict=NUM_PREDICT,
                **(
                    {
                        "tokenizer_qualification":
                            tokenizer_qualification,
                    }
                    if tokenizer_qualification is not None
                    else {}
                ),
            )
        else:
            response = generate(
                model,
                prepared["prompt"],
                num_ctx=NUM_CTX,
                num_predict=NUM_PREDICT,
            )

        if identity(model) != plan["model_identity"]:
            raise RuntimeError("Model identity changed during repair.")

        metadata = coding_candidate_metadata(
            response, job["case_id"]
        )

        if metadata["candidate_sha256"] == prepared["parent"]["candidate_sha256"]:
            metadata["quality_status"] = "unchanged_candidate"

        record = {
            "model": model,
            "model_identity": plan["model_identity"],
            "job": job,
            "response": response,
            "answer_complete": (
                response.get("done") is True
                and response.get("done_reason") == "stop"
            ),
            "client_duration_seconds": round(
                time.monotonic() - started, 3
            ),
            "repair_kind": repair_kind,
            "repair_parent": prepared["parent"],
            "repair_prompt_sha256": hashlib.sha256(
                prepared["prompt"].encode("utf-8")
            ).hexdigest(),
            **metadata,
        }

        if dynamic_profile_sha256 is not None:
            record["workload_profile_sha256"] = (
                dynamic_profile_sha256
            )

            record["resource_profile_source"] = (
                "workload_registry"
            )

            record["repair_feedback_mode"] = (
                prepared["feedback_mode"]
            )

        finish_job(
            repair_checkpoint,
            job["job_id"],
            record,
            status="completed",
        )

        return {
            "status": record["quality_status"],
            "repair_kind": repair_kind,
            "source_model": source_model,
            "repair_model": model,
            "repair_model_identity": plan["model_identity"],
            "generation_started": True,
            "candidate_executed": False,
            "candidate_sha256": record["candidate_sha256"],
            "repair_checkpoint": str(repair_checkpoint),
            **(
                {
                    "workload_profile_sha256":
                        dynamic_profile_sha256,
                    "resource_profile_source":
                        "workload_registry",
                    "repair_feedback_mode":
                        prepared["feedback_mode"],
                }
                if dynamic_profile_sha256 is not None
                else {}
            ),
            "parent": prepared["parent"],
            "cloud_api_requests": 0,
        }

    except ResourceAdmissionError as error:
        recover_interrupted_jobs(
            repair_checkpoint, confirmed_idle=True
        )

        return {
            "status": "resource_blocked",
            "repair_kind": repair_kind,
            "source_model": source_model,
            "repair_model": model,
            "generation_started": False,
            "candidate_executed": False,
            "error": str(error),
            "cloud_api_requests": 0,
        }

    except Exception as error:
        finish_job(
            repair_checkpoint,
            job["job_id"],
            {
                "model": model,
                "job": job,
                "error": str(error),
            },
            status="failed",
        )

        raise


def main():
    parser = argparse.ArgumentParser(
        description="Generate one bounded local coding repair."
    )

    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--acceptance", type=Path, required=True)
    parser.add_argument("--repair-checkpoint", type=Path, required=True)

    parser.add_argument(
        "--repair-model",
        help="Optional alternative local model for cross-model repair.",
    )

    parser.add_argument(
        "--workload-registry",
        type=Path,
        help="Explicit registry-backed local self-repair.",
    )

    parser.add_argument("--tokenizer-report", type=Path)
    parser.add_argument("--tokenizer-executable", type=Path)
    parser.add_argument("--tokenizer-model-root", type=Path)

    args = parser.parse_args()

    tokenizer_options = (
        args.tokenizer_report,
        args.tokenizer_executable,
        args.tokenizer_model_root,
    )

    qualification = None

    if any(option is not None for option in tokenizer_options):
        if not all(option is not None for option in tokenizer_options):
            parser.error("All three tokenizer options are required.")

        from workbench.evaluation_tokenizer import TokenizerQualification

        qualification = TokenizerQualification(*tokenizer_options)

    root = Path(__file__).resolve().parents[1]

    catalog = json.loads(
        (root / "workbench/evaluation_catalog.json")
        .read_text(encoding="utf-8")
    )

    acceptance = json.loads(
        args.acceptance.read_text(encoding="utf-8")
    )

    result = run_self_repair(
        root,
        catalog,
        args.checkpoint,
        acceptance,
        args.repair_checkpoint,
        repair_model=args.repair_model,
        workload_registry=args.workload_registry,
        tokenizer_qualification=qualification,
    )

    print(json.dumps(result, indent=2, ensure_ascii=False))

    return 2 if result["status"] == "resource_blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())
