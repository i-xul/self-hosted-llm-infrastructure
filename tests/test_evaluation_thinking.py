"""Offline thinking-mode integration, resource and checkpoint tests."""

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from workbench.evaluation_catalog import build_plan
from workbench.evaluation_checkpoint import read_job_results
from workbench.evaluation_dynamic_admission import generate_dynamic, resolve_profile
from workbench.evaluation_engine import run_prompt_jobs
from workbench.evaluation_profile_report import build_profile_report
from workbench.evaluation_thinking import resolve_thinking_policy
from workbench.evaluation_workload_calibration import build_payload, calibration_admission
from workbench.evaluation_workload_profiles import build_profile, digest_json
from workbench.repository_model_profiles import PRIMARY_MODEL
from workbench.resource_admission import ResourceAdmissionError, ResourceSnapshot
from test_evaluation_workload_profiles import evidence, IDENTITY as CALIBRATION_IDENTITY

ROOT = Path(__file__).resolve().parents[1]
CATALOG = json.loads((ROOT / "workbench/evaluation_catalog.json").read_text(encoding="utf-8"))
MODEL = PRIMARY_MODEL
IDENTITY = {"model": MODEL, "digest": "a" * 64, "ollama_version": "test-version"}
METADATA = {"metadata_sha256": "b" * 64, "ollama_version": "test-version"}
FIXTURE = {"name": MODEL, "digest": IDENTITY["digest"],
           "supports_thinking": True, "capabilities": ["completion", "thinking"]}
PROFILE = {
    "model": MODEL, "model_identity": IDENTITY, "thinking": True,
    "context": 8192, "generation_limit": 2048, "prompt_tokens": 4000,
    "qualification": "benchmark_workload_candidate", "production_authorized": False,
    "gpu_name": "AMD Radeon RX 7800 XT", "gpu_capacity_gib": 16.0,
    "required_free_ram_gib": 12.0, "required_free_vram_gib": 10.0,
}
RECORD = {"profile": PROFILE,
          "evidence": {"admission": {"metadata_sha256": METADATA["metadata_sha256"]},
                       "samples": [{"missing_gpu_identities": []}]}}
RESPONSE = {"model": MODEL, "done": True, "done_reason": "stop",
            "response": "Simulated answer.", "thinking": "Simulated reasoning.",
            "prompt_eval_count": 100, "eval_count": 20,
            "eval_duration": 500_000_000}


class ThinkingTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.checkpoint = self.root / "full.sqlite3"
        self.registry = self.root / "thinking.json"
        self.plan = build_plan(ROOT, CATALOG, MODEL, "full")
        self.generate = Mock(return_value={**RESPONSE, "thinking": ""})

        for module, name, value in (
            ("evaluation_thinking", "collect_metadata", METADATA),
            ("evaluation_thinking", "verify_metadata", [FIXTURE]),
            ("evaluation_dynamic_admission", "read_registry", {"records": [RECORD]}),
            ("evaluation_dynamic_admission", "collect_metadata", METADATA),
            ("evaluation_dynamic_admission", "verify_metadata", [FIXTURE]),
            ("evaluation_dynamic_admission", "read_snapshot",
             ResourceSnapshot(free_ram_gib=20, dedicated_gpu_used_gib=1,
                              gpu_capacity_gib=16)),
            ("evaluation_dynamic_admission", "request_local_generation", RESPONSE),
        ):
            patcher = patch("workbench." + module + "." + name, return_value=value)
            mocked = patcher.start()
            self.addCleanup(patcher.stop)
            setattr(self, module + "_" + name, mocked)

    def invoke(self, **kwargs):
        options = dict(include_thinking=True, thinking_registry=self.registry,
                       thinking_only=True, max_jobs=20,
                       identity=lambda model: IDENTITY, generate=self.generate)
        options.update(kwargs)
        return run_prompt_jobs(ROOT, CATALOG, self.plan, self.checkpoint, **options)

    def direct(self, **kwargs):
        options = dict(num_ctx=8192, num_predict=2048, thinking=True)
        options.update(kwargs)
        return generate_dynamic(self.registry, digest_json(PROFILE), MODEL,
                                "Short prompt.", **options)

    def test_true_mode_calibration_payload(self):
        payload = build_payload(FIXTURE, thinking=True)
        self.assertIs(payload["think"], True)
        self.assertEqual(payload["options"]["num_predict"], 2048)

    def test_unsupported_calibration_payload(self):
        with self.assertRaises(ValueError):
            build_payload({"name": MODEL, "capabilities": ["completion"]}, thinking=True)

    def test_true_calibration_profile(self):
        item = evidence()
        item["thinking"] = True
        item["response"]["thinking"] = "Simulated reasoning."
        self.assertIs(build_profile(item, CALIBRATION_IDENTITY)["thinking"], True)

    def test_missing_calibration_thinking_output(self):
        item = evidence()
        item["thinking"] = True
        with self.assertRaises(ValueError):
            build_profile(item, CALIBRATION_IDENTITY)

    def test_mode_profile_mismatch(self):
        with self.assertRaises(ValueError):
            resolve_profile(self.registry, MODEL)

    def test_required_registry(self):
        with self.assertRaises(ValueError):
            self.invoke(thinking_registry=None)
        self.assertFalse(self.checkpoint.exists())

    def test_unknown_capability(self):
        self.evaluation_thinking_verify_metadata.return_value = [
            {**FIXTURE, "supports_thinking": None}]
        with self.assertRaises(ValueError):
            self.invoke()
        self.assertFalse(self.checkpoint.exists())

    def test_unsupported_model_skips_without_attempts(self):
        self.evaluation_thinking_verify_metadata.return_value = [
            {**FIXTURE, "supports_thinking": False, "capabilities": ["completion"]}]
        report = self.invoke(thinking_registry=None)
        self.assertEqual(report["progress"]["skipped"], 12)
        self.assertEqual(report["progress"]["pending"], 39)
        self.assertEqual(report["thinking_jobs_skipped_this_run"], 12)
        self.evaluation_dynamic_admission_request_local_generation.assert_not_called()
        self.generate.assert_not_called()
        records = read_job_results(self.checkpoint)
        for record in records:
            self.assertEqual(record["attempts"], 0)
        self.assertEqual(self.invoke(thinking_registry=None)["thinking_jobs_skipped_this_run"], 0)
        profile = build_profile_report(ROOT, CATALOG, self.checkpoint,
                                       dataset_kind="simulation")
        self.assertEqual(profile["conditional_jobs"]["skipped"], 12)

    def test_qualified_thinking_only(self):
        report = self.invoke()
        self.assertEqual(report["progress"]["completed"], 12)
        self.assertEqual(report["progress"]["pending"], 39)
        self.assertEqual(self.evaluation_dynamic_admission_request_local_generation.call_count, 12)
        for call in self.evaluation_dynamic_admission_request_local_generation.call_args_list:
            self.assertIs(call.args[0]["think"], True)
        self.generate.assert_not_called()
        profile = build_profile_report(ROOT, CATALOG, self.checkpoint,
                                       dataset_kind="simulation")
        self.assertEqual(profile["conditional_jobs"]["thinking_output_observed"], 12)
        self.assertEqual(profile["conditional_jobs"]["exact_tokenizer_matches"], 0)

    def test_resume_no_duplicates(self):
        self.invoke(max_jobs=1)
        report = self.invoke()
        self.assertEqual(report["progress"]["completed"], 12)
        self.assertEqual(report["executions_completed_this_run"], 11)

    def test_mixed_prompt_execution(self):
        report = self.invoke(thinking_only=False, max_jobs=100)
        self.assertEqual(report["progress"]["completed"], 42)
        self.assertEqual(report["progress"]["pending"], 9)
        self.assertEqual(self.generate.call_count, 30)
        self.assertEqual(self.evaluation_dynamic_admission_request_local_generation.call_count, 12)

    def test_resource_block_keeps_pending(self):
        self.evaluation_dynamic_admission_read_snapshot.return_value = ResourceSnapshot(
            free_ram_gib=1, dedicated_gpu_used_gib=1, gpu_capacity_gib=16)
        result = self.invoke()
        self.assertEqual(result["stop_reason"], "resource_blocked")
        self.assertEqual(result["progress"]["pending"], 51)
        self.evaluation_dynamic_admission_request_local_generation.assert_not_called()

    def test_changed_profile_rejects_resume(self):
        self.invoke(max_jobs=1)
        changed = copy.deepcopy(RECORD)
        changed["profile"]["required_free_ram_gib"] = 13
        self.evaluation_dynamic_admission_read_registry.return_value = {"records": [changed]}
        with self.assertRaises(RuntimeError):
            self.invoke()
        self.assertEqual(self.evaluation_dynamic_admission_request_local_generation.call_count, 1)

    def test_tokenizer_off_qualification_not_reused(self):
        with self.assertRaises(ResourceAdmissionError):
            self.direct(tokenizer_qualification=object())
        self.evaluation_dynamic_admission_request_local_generation.assert_not_called()

    def test_capability_rechecked_before_generation(self):
        self.evaluation_dynamic_admission_verify_metadata.return_value = [
            {**FIXTURE, "capabilities": ["completion"]}]
        with self.assertRaises(ResourceAdmissionError):
            self.direct()
        self.evaluation_dynamic_admission_request_local_generation.assert_not_called()

    def test_actual_token_budget_mismatch(self):
        self.evaluation_dynamic_admission_request_local_generation.return_value = {
            **RESPONSE, "prompt_eval_count": 4000}
        with self.assertRaises(RuntimeError):
            self.direct()

    def test_truncated_thinking_answer_is_incomplete(self):
        self.evaluation_dynamic_admission_request_local_generation.return_value = {
            **RESPONSE, "done_reason": "length", "response": "", "eval_count": 2048}
        report = self.invoke(max_jobs=1)
        self.assertEqual(report["progress"]["completed"], 1)
        records = read_job_results(self.checkpoint)
        result = next(row["result"] for row in records if row["status"] == "completed")
        self.assertFalse(result["answer_complete"])

    def test_full_execution_with_coding_pass(self):
        self.invoke(thinking_only=False, max_jobs=100)
        report = self.invoke(thinking_only=False, coding_only=True, max_jobs=100)
        self.assertEqual(report["progress"]["completed"], 51)
        self.assertEqual(report["progress"]["pending"], 0)

    def test_existing_profile_calibration_requires_normal_admission(self):
        with patch("workbench.evaluation_workload_calibration.plan_model_onboarding") as plan:
            value = {"existing_profile": True, "status": "existing_profile_ready",
                     "existing_decision": {"admission_mode": "mixed_estimate"},
                     "candidate_for_calibration": False}
            plan.return_value = value
            self.assertFalse(calibration_admission({}, MODEL, None, True)["candidate_for_calibration"])
            plan.return_value = {**value, "existing_decision": {"admission_mode": "normal"}}
            self.assertTrue(calibration_admission({}, MODEL, None, True)["candidate_for_calibration"])
            self.assertFalse(calibration_admission({}, MODEL, None, False)["candidate_for_calibration"])

    def test_off_tokenizer_binding_retained_but_not_applied_to_thinking(self):
        model = "qwen3:8b"
        identity = {**IDENTITY, "model": model}
        profile = {**PROFILE, "model": model, "model_identity": identity}
        on = {**RECORD, "profile": profile}
        off = {**RECORD, "profile": {**profile, "thinking": False}}
        off_path = self.root / "off.json"
        self.plan = build_plan(ROOT, CATALOG, model, "full")
        fixture = {**FIXTURE, "name": model}
        self.evaluation_thinking_verify_metadata.return_value = [fixture]
        self.evaluation_dynamic_admission_verify_metadata.return_value = [fixture]
        self.evaluation_dynamic_admission_read_registry.side_effect = (
            lambda path: {"records": [off if path == off_path else on]}
        )
        self.evaluation_dynamic_admission_request_local_generation.return_value = {
            **RESPONSE, "model": model}
        with patch("workbench.evaluation_tokenizer.qualification_binding",
                   return_value={"qualification_sha256": "c" * 64,
                                 "tokenizer_sha256": "d" * 64,
                                 "gguf_sha256": "e" * 64}), patch(
                   "workbench.evaluation_tokenizer.measure_token_input") as counter:
            self.invoke(workload_registry=off_path, tokenizer_qualification=object(),
                        identity=lambda name: identity, max_jobs=1)
            counter.assert_not_called()
        report = build_profile_report(ROOT, CATALOG, self.checkpoint,
                                      dataset_kind="simulation")
        self.assertEqual(report["conditional_jobs"]["completed"], 1)
        self.assertEqual(report["conditional_jobs"]["exact_tokenizer_matches"], 0)

    def test_non_full_rejected(self):
        self.plan = build_plan(ROOT, CATALOG, MODEL, "quick")
        with self.assertRaises(ValueError):
            self.invoke()

    def test_legacy_full_remains_compatible(self):
        report = self.invoke(include_thinking=False, thinking_only=False,
                             thinking_registry=None, max_jobs=100)
        self.assertEqual(report["progress"]["completed"], 30)
        self.assertEqual(report["progress"]["pending"], 21)


if __name__ == "__main__":
    unittest.main()
