"""Tests for explicit registry-backed benchmark execution."""

import json
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from workbench.evaluation_catalog import build_plan
from workbench.evaluation_checkpoint import read_job_results
from workbench.evaluation_engine import run_prompt_jobs
from workbench.evaluation_dynamic_admission import generate_dynamic
from workbench.evaluation_workload_profiles import digest_json
from workbench.resource_admission import (
    ResourceAdmissionError,
    ResourceSnapshot,
)


ROOT = Path(__file__).resolve().parents[1]
CATALOG = json.loads(
    (ROOT / "workbench/evaluation_catalog.json").read_text(
        encoding="utf-8"
    )
)

MODEL = "dynamic-test:8b"

IDENTITY = {
    "model": MODEL,
    "digest": "a" * 64,
    "ollama_version": "test-version",
}

PROFILE = {
    "model": MODEL,
    "model_identity": IDENTITY,
    "gpu_name": "AMD Radeon RX 7800 XT",
    "gpu_capacity_gib": 16.0,
    "context": 8192,
    "generation_limit": 2048,
    "prompt_tokens": 4000,
    "thinking": False,
    "required_free_ram_gib": 12.0,
    "required_free_vram_gib": 10.0,
    "qualification": "benchmark_workload_candidate",
    "production_authorized": False,
}

RECORD = {
    "profile": PROFILE,
    "evidence": {
        "admission": {"metadata_sha256": "metadata-test"},
        "samples": [{"missing_gpu_identities": []}],
    },
}

RESPONSE = {
    "model": MODEL,
    "response": "Test answer.",
    "done": True,
    "done_reason": "stop",
    "eval_count": 4,
}


class DynamicAdmissionTests(unittest.TestCase):

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

        module = "workbench.evaluation_dynamic_admission"

        for function, value in (
            ("resolve_profile", RECORD),
            ("collect_metadata", {
                "metadata_sha256": "metadata-test",
                "ollama_version": "test-version",
            }),
            ("verify_metadata", [{
                "digest": IDENTITY["digest"],
                "capabilities": ["completion", "thinking"],
            }]),
            ("read_snapshot", ResourceSnapshot(
                free_ram_gib=20,
                dedicated_gpu_used_gib=1,
                gpu_capacity_gib=16,
            )),
            ("request_local_generation", RESPONSE),
        ):
            patcher = patch(module + "." + function, return_value=value)
            mocked = patcher.start()
            self.addCleanup(patcher.stop)
            setattr(self, function, mocked)

    def invoke(self, **changes):
        kwargs = {
            "num_ctx": 8192,
            "num_predict": 2048,
        }

        kwargs.update(changes)

        return generate_dynamic(
            self.directory / "registry.json",
            digest_json(PROFILE),
            MODEL,
            "Short test prompt.",
            **kwargs,
        )



    def test_engine_passes_tokenizer_binding(self):
        binding = {
            "qualification_sha256": "a" * 64,
            "tokenizer_sha256": "b" * 64,
            "gguf_sha256": "c" * 64,
        }

        qualification = object()

        measurement = {
            **binding,
            "tokens": 1200,
            "input_bound": 1456,
        }

        self.request_local_generation.return_value = {
            **RESPONSE,
            "prompt_eval_count": 1200,
        }

        checkpoint = self.directory / "tokenizer.sqlite3"

        with patch(
            "workbench.evaluation_tokenizer.qualification_binding",
            return_value=binding,
        ) as bind, patch(
            "workbench.evaluation_tokenizer.measure_token_input",
            return_value=measurement,
        ) as measure:

            result = run_prompt_jobs(
                ROOT,
                CATALOG,
                build_plan(ROOT, CATALOG, MODEL, "quick"),
                checkpoint,
                workload_registry=self.directory / "registry.json",
                tokenizer_qualification=qualification,
                identity=lambda model: IDENTITY,
                max_jobs=1,
            )

        self.assertIsNone(result["error"])
        self.assertEqual(result["progress"]["completed"], 1)

        bind.assert_called_once_with(qualification, MODEL, IDENTITY)
        measure.assert_called_once()

        records = read_job_results(checkpoint)

        record = next(
            row["result"]
            for row in records
            if row["status"] == "completed"
        )

        measured = record["response"]["input_token_measurement"]

        self.assertTrue(measured["exact_match"])
        self.assertEqual(measured["qualification_sha256"], "a" * 64)
        self.assertEqual(measured["ollama_prompt_tokens"], 1200)

    def test_changed_tokenizer_binding_blocks_generation(self):
        binding = {
            "qualification_sha256": "a" * 64,
            "tokenizer_sha256": "b" * 64,
            "gguf_sha256": "c" * 64,
        }

        with patch(
            "workbench.evaluation_tokenizer.measure_token_input",
            return_value={
                **binding,
                "qualification_sha256": "d" * 64,
                "tokens": 1200,
                "input_bound": 1456,
            },
        ):
            with self.assertRaises(ResourceAdmissionError):
                self.invoke(
                    tokenizer_qualification=object(),
                    expected_tokenizer_binding=binding,
                )

        self.request_local_generation.assert_not_called()

    def test_engine_requires_registry_for_tokenizer(self):
        with self.assertRaises(ValueError):
            run_prompt_jobs(
                ROOT,
                CATALOG,
                build_plan(ROOT, CATALOG, MODEL, "quick"),
                self.directory / "no-registry.sqlite3",
                tokenizer_qualification=object(),
                identity=lambda model: IDENTITY,
            )

        self.request_local_generation.assert_not_called()

    def test_dynamic_generation(self):
        self.assertEqual(self.invoke(), RESPONSE)

        payload = self.request_local_generation.call_args.args[0]

        self.assertFalse(payload["think"])
        self.assertEqual(payload["keep_alive"], 0)

    def test_low_memory_blocks(self):
        self.read_snapshot.return_value = ResourceSnapshot(
            free_ram_gib=2,
            dedicated_gpu_used_gib=1,
            gpu_capacity_gib=16,
        )

        with self.assertRaises(ResourceAdmissionError):
            self.invoke()

        self.request_local_generation.assert_not_called()

    def test_unqualified_context_blocks(self):
        with self.assertRaises(ResourceAdmissionError):
            self.invoke(num_ctx=12288)

        self.request_local_generation.assert_not_called()

    def test_unqualified_generation_budget_blocks(self):
        with self.assertRaises(ResourceAdmissionError):
            self.invoke(num_predict=4096)

        self.request_local_generation.assert_not_called()

    def test_changed_profile_blocks(self):
        self.resolve_profile.return_value = {
            **RECORD,
            "profile": dict(PROFILE, required_free_ram_gib=1),
        }

        with self.assertRaises(ResourceAdmissionError):
            self.invoke()

        self.request_local_generation.assert_not_called()

    def test_changed_metadata_blocks(self):
        self.collect_metadata.return_value["metadata_sha256"] = "changed"

        with self.assertRaises(ResourceAdmissionError):
            self.invoke()

        self.request_local_generation.assert_not_called()

    def test_engine_records_dynamic_profile(self):
        plan = build_plan(ROOT, CATALOG, MODEL, "quick")
        checkpoint = self.directory / "evaluation.sqlite3"

        result = run_prompt_jobs(
            ROOT,
            CATALOG,
            plan,
            checkpoint,
            workload_registry=self.directory / "registry.json",
            identity=lambda model: IDENTITY,
        )

        self.assertEqual(result["progress"]["completed"], 1)

        records = read_job_results(checkpoint)

        completed = next(
            item["result"]
            for item in records
            if item["status"] == "completed"
        )

        self.assertEqual(
            completed["workload_profile_sha256"],
            digest_json(PROFILE),
        )

        self.assertEqual(
            completed["resource_profile_source"],
            "workload_registry",
        )

    def test_resource_block_preserves_pending_job(self):
        self.read_snapshot.return_value = ResourceSnapshot(
            free_ram_gib=2,
            dedicated_gpu_used_gib=1,
            gpu_capacity_gib=16,
        )

        result = run_prompt_jobs(
            ROOT,
            CATALOG,
            build_plan(ROOT, CATALOG, MODEL, "quick"),
            self.directory / "blocked.sqlite3",
            workload_registry=self.directory / "registry.json",
            identity=lambda model: IDENTITY,
        )

        self.assertEqual(result["stop_reason"], "resource_blocked")
        self.assertEqual(result["progress"]["pending"], 4)
        self.assertEqual(result["progress"]["running"], 0)

        self.request_local_generation.assert_not_called()



    def test_dynamic_coding_job_for_review(self):
        plan = build_plan(ROOT, CATALOG, MODEL, "quick")
        checkpoint = self.directory / "coding.sqlite3"

        self.request_local_generation.return_value = {
            **RESPONSE,
            "response": "VALUE = 1" + chr(10),
        }

        result = run_prompt_jobs(
            ROOT,
            CATALOG,
            plan,
            checkpoint,
            coding_only=True,
            workload_registry=self.directory / "registry.json",
            identity=lambda model: IDENTITY,
        )

        self.assertIsNone(result["error"])
        self.assertEqual(result["progress"]["completed"], 1)
        self.assertEqual(result["progress"]["pending"], 3)

        records = read_job_results(checkpoint)

        record = next(
            item for item in records
            if item["status"] == "completed"
        )

        self.assertEqual(
            record["job_id"],
            "coding:service-config-validation:r1:off",
        )

        candidate = record["result"]

        self.assertEqual(
            candidate["quality_status"],
            "review_required",
        )

        self.assertFalse(candidate["candidate_executed"])
        self.assertTrue(candidate["candidate_sha256"])

        self.assertEqual(
            candidate["workload_profile_sha256"],
            digest_json(PROFILE),
        )

        self.assertEqual(
            candidate["resource_profile_source"],
            "workload_registry",
        )

        self.request_local_generation.assert_called_once()

    def test_oversized_dynamic_prompt_blocks(self):
        with self.assertRaises(ResourceAdmissionError):
            generate_dynamic(
                self.directory / "registry.json",
                digest_json(PROFILE),
                MODEL,
                "x" * 10000,
                num_ctx=8192,
                num_predict=2048,
            )

        self.request_local_generation.assert_not_called()



    def create_dynamic_repair_target(self, source=None):
        from unittest.mock import Mock

        from workbench.evaluation_coding import (
            reviewed_candidate,
            expected_test_names,
            read_fixture,
        )

        checkpoint = self.directory / "original-repair.sqlite3"

        if source is None:
            source = "VALUE = 1" + chr(10)

        self.request_local_generation.return_value = {
            **RESPONSE,
            "response": source,
        }

        result = run_prompt_jobs(
            ROOT,
            CATALOG,
            build_plan(ROOT, CATALOG, MODEL, "quick"),
            checkpoint,
            coding_only=True,
            workload_registry=self.directory / "registry.json",
            identity=lambda model: IDENTITY,
        )

        self.assertIsNone(result["error"])

        record = next(
            row["result"]
            for row in read_job_results(checkpoint)
            if row["status"] == "completed"
        )

        case = next(
            item for item in CATALOG["cases"]
            if item["id"] == "coding:service-config-validation"
        )

        names = expected_test_names(
            read_fixture(ROOT, case, "test_acceptance.py")
        )

        runner = Mock()

        runner.run_reviewed.return_value = {
            "candidate_sha256": record["candidate_sha256"],
            "accepted": False,
            "total_tests": len(names),
            "passed": 0,
            "failed": len(names),
            "errors": 0,
            "exit_code": 1,
            "test_results": [
                {"test": name, "status": "FAIL"}
                for name in names
            ],
            "output": "Simulated failure feedback.",
        }

        acceptance = reviewed_candidate(
            ROOT,
            CATALOG,
            checkpoint,
            "coding:service-config-validation:r1:off",
            record["candidate_sha256"],
            runner=runner,
        )

        self.request_local_generation.reset_mock()

        self.request_local_generation.return_value = {
            **RESPONSE,
            "response": "VALUE = 2" + chr(10),
        }

        return checkpoint, acceptance

    def invoke_dynamic_repair(self, checkpoint, acceptance, **changes):
        from workbench.evaluation_repair import run_self_repair

        options = {
            "workload_registry": self.directory / "registry.json",
            "identity": lambda model: IDENTITY,
        }

        options.update(changes)

        return run_self_repair(
            ROOT,
            CATALOG,
            checkpoint,
            acceptance,
            self.directory / "repaired.sqlite3",
            **options,
        )

    def test_dynamic_self_repair(self):
        checkpoint, acceptance = self.create_dynamic_repair_target()

        before = checkpoint.read_bytes()

        result = self.invoke_dynamic_repair(
            checkpoint, acceptance
        )

        self.assertEqual(result["status"], "review_required")
        self.assertFalse(result["candidate_executed"])

        self.assertEqual(
            result["workload_profile_sha256"],
            digest_json(PROFILE),
        )

        record = next(
            row["result"]
            for row in read_job_results(
                self.directory / "repaired.sqlite3"
            )
            if row["status"] == "completed"
        )

        self.assertEqual(
            record["resource_profile_source"],
            "workload_registry",
        )

        self.assertEqual(
            record["repair_parent"]["candidate_sha256"],
            acceptance["candidate_sha256"],
        )

        self.assertEqual(checkpoint.read_bytes(), before)

        self.request_local_generation.assert_called_once()

    def test_dynamic_repair_requires_registry(self):
        checkpoint, acceptance = self.create_dynamic_repair_target()

        with self.assertRaises(ValueError):
            self.invoke_dynamic_repair(
                checkpoint, acceptance, workload_registry=None
            )

        self.request_local_generation.assert_not_called()

    def test_dynamic_repair_rejects_changed_profile(self):
        checkpoint, acceptance = self.create_dynamic_repair_target()

        self.resolve_profile.return_value = {
            **RECORD,
            "profile": dict(PROFILE, required_free_ram_gib=1),
        }

        with self.assertRaises(ValueError):
            self.invoke_dynamic_repair(checkpoint, acceptance)

        self.request_local_generation.assert_not_called()

    def test_dynamic_repair_rejects_cross_model(self):
        checkpoint, acceptance = self.create_dynamic_repair_target()

        with self.assertRaises(ValueError):
            self.invoke_dynamic_repair(
                checkpoint,
                acceptance,
                repair_model="other-model:8b",
            )

        self.request_local_generation.assert_not_called()

    def test_dynamic_repair_oversized_feedback_preserves_checkpoint(self):
        checkpoint, acceptance = self.create_dynamic_repair_target(
            "VALUE = 1" + chr(10) + "# " + "x" * 6000
        )

        before = checkpoint.read_bytes()

        acceptance["evaluation"]["output"] = "x" * 6000

        result = self.invoke_dynamic_repair(
            checkpoint, acceptance
        )

        self.assertEqual(result["status"], "resource_blocked")
        self.assertFalse(result["generation_started"])
        self.assertFalse(result["candidate_executed"])

        records = read_job_results(
            self.directory / "repaired.sqlite3"
        )

        self.assertTrue(
            all(row["status"] == "pending" for row in records)
        )

        self.assertEqual(checkpoint.read_bytes(), before)

        self.request_local_generation.assert_not_called()




    def test_compact_feedback_preserves_test_outcomes(self):
        from workbench.evaluation_repair import compact_test_feedback

        evaluation = {
            "test_results": [
                {"test": "test_good", "status": "ok"},
                {"test": "test_bad", "status": "FAIL"},
                {"test": "test_missing", "status": "ERROR"},
            ],
            "output": (
                "FAIL: test_bad (suite.Tests)" + chr(10)
                + "Traceback..." + chr(10)
                + "AssertionError: incorrect value" + chr(10)
                + "ERROR: test_missing (suite.Tests)" + chr(10)
                + "Traceback..." + chr(10)
                + "KeyError: timeout" + chr(10)
            ),
        }

        feedback = compact_test_feedback(evaluation)

        self.assertIn("test_good: ok", feedback)
        self.assertIn("test_bad: FAIL", feedback)
        self.assertIn("test_missing: ERROR", feedback)
        self.assertIn("AssertionError: incorrect value", feedback)
        self.assertIn("KeyError: timeout", feedback)
        self.assertNotIn("Traceback", feedback)

    def test_dynamic_repair_compacts_long_feedback(self):
        checkpoint, acceptance = self.create_dynamic_repair_target()

        acceptance["evaluation"]["output"] = "x" * 6000

        result = self.invoke_dynamic_repair(
            checkpoint, acceptance
        )

        self.assertEqual(result["status"], "review_required")

        self.assertEqual(
            result["repair_feedback_mode"], "compact"
        )

        payload = self.request_local_generation.call_args.args[0]

        self.assertNotIn("x" * 100, payload["prompt"])

        self.assertIn("VALUE = 1", payload["prompt"])

        for row in acceptance["evaluation"]["test_results"]:
            self.assertIn(row["test"], payload["prompt"])

        self.assertLessEqual(
            len(payload["prompt"].encode("utf-8")) + 256,
            PROFILE["prompt_tokens"],
        )

    def test_compact_prompt_preserves_parent_evidence(self):
        from workbench.evaluation_repair import prepare_repair

        checkpoint, acceptance = self.create_dynamic_repair_target()

        acceptance["evaluation"]["output"] = "x" * 6000

        full = prepare_repair(
            ROOT, CATALOG, checkpoint, acceptance
        )

        compact = prepare_repair(
            ROOT,
            CATALOG,
            checkpoint,
            acceptance,
            compact_feedback=True,
        )

        self.assertEqual(full["parent"], compact["parent"])
        self.assertEqual(full["job"], compact["job"])
        self.assertEqual(full["plan"], compact["plan"])

        self.assertEqual(compact["feedback_mode"], "compact")

        self.assertLess(
            len(compact["prompt"]),
            len(full["prompt"]),
        )

        self.assertIn("VALUE = 1", compact["prompt"])

        self.request_local_generation.assert_not_called()




    def test_tokenizer_gate_admits_qualified_input(self):
        self.request_local_generation.return_value = {
            **RESPONSE,
            "prompt_eval_count": 1200,
        }

        with patch(
            "workbench.evaluation_tokenizer.measure_token_input",
            return_value={"tokens": 1200, "input_bound": 1456},
        ):
            result = generate_dynamic(
                self.directory / "registry.json",
                digest_json(PROFILE),
                MODEL,
                "x" * 6000,
                num_ctx=8192,
                num_predict=2048,
                tokenizer_qualification=object(),
            )

        self.assertTrue(
            result["input_token_measurement"]["exact_match"]
        )

        self.request_local_generation.assert_called_once()

    def test_tokenizer_gate_rejects_excessive_tokens(self):
        with patch(
            "workbench.evaluation_tokenizer.measure_token_input",
            return_value={"tokens": 5000},
        ):
            with self.assertRaises(ResourceAdmissionError):
                self.invoke(tokenizer_qualification=object())

        self.request_local_generation.assert_not_called()

    def test_tokenizer_gate_rejects_invalid_actual_count(self):
        self.request_local_generation.return_value = {
            **RESPONSE,
            "prompt_eval_count": 1201,
        }

        with patch(
            "workbench.evaluation_tokenizer.measure_token_input",
            return_value={"tokens": 1200},
        ):
            with self.assertRaises(RuntimeError):
                self.invoke(tokenizer_qualification=object())

        self.request_local_generation.assert_called_once()

    def test_tokenizer_repair_preserves_full_feedback(self):
        checkpoint, acceptance = self.create_dynamic_repair_target()

        acceptance["evaluation"]["output"] = "x" * 6000

        self.request_local_generation.return_value = {
            **RESPONSE,
            "prompt_eval_count": 1200,
            "response": "VALUE = 2" + chr(10),
        }

        with patch(
            "workbench.evaluation_tokenizer.measure_token_input",
            return_value={"tokens": 1200, "input_bound": 1456},
        ):
            result = self.invoke_dynamic_repair(
                checkpoint,
                acceptance,
                tokenizer_qualification=object(),
            )

        self.assertEqual(result["status"], "review_required")
        self.assertEqual(result["repair_feedback_mode"], "full")

        payload = self.request_local_generation.call_args.args[0]

        self.assertIn("x" * 100, payload["prompt"])

        self.assertFalse(result["candidate_executed"])

    def test_tokenizer_gate_preserves_ram_admission(self):
        self.read_snapshot.return_value = ResourceSnapshot(
            free_ram_gib=2,
            dedicated_gpu_used_gib=1,
            gpu_capacity_gib=16,
        )

        with patch(
            "workbench.evaluation_tokenizer.measure_token_input",
            return_value={"tokens": 1200},
        ):
            with self.assertRaises(ResourceAdmissionError):
                self.invoke(tokenizer_qualification=object())

        self.request_local_generation.assert_not_called()

    def test_tokenizer_qualification_failure_blocks_generation(self):
        with patch(
            "workbench.evaluation_tokenizer.measure_token_input",
            side_effect=ValueError("Invalid qualification"),
        ):
            with self.assertRaises(ResourceAdmissionError):
                self.invoke(tokenizer_qualification=object())

        self.request_local_generation.assert_not_called()


if __name__ == "__main__":
    unittest.main()
