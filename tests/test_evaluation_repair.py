"""Checkpoint-based self-repair regression tests."""

import copy
import hashlib
import json
import tempfile
import unittest

from pathlib import Path
from unittest.mock import Mock, patch

from workbench.evaluation_catalog import build_plan

from workbench.evaluation_checkpoint import read_job_results

from workbench.evaluation_engine import run_prompt_jobs

from workbench.evaluation_coding import (
    expected_test_names,
    read_fixture,
    reviewed_candidate,
)

from workbench.evaluation_repair import (
    prepare_repair,
    run_self_repair,
)

from workbench.repository_model_profiles import PRIMARY_MODEL

from workbench.resource_admission import ResourceAdmissionError


ROOT = Path(__file__).resolve().parents[1]

CATALOG = json.loads(
    (ROOT / "workbench/evaluation_catalog.json")
    .read_text(encoding="utf-8")
)

CASE_ID = "coding:service-config-validation"
JOB_ID = CASE_ID + ":r1:off"

CASE = next(
    case for case in CATALOG["cases"]
    if case["id"] == CASE_ID
)


class EvaluationRepairTests(unittest.TestCase):

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)

        base = Path(temporary.name)

        self.checkpoint = base / "original.sqlite3"
        self.repaired = base / "repair.sqlite3"

        self.plan = build_plan(
            ROOT, CATALOG, PRIMARY_MODEL, "quick"
        )

        self.identity = Mock(return_value={
            "model": PRIMARY_MODEL,
            "digest": "a" * 64,
            "ollama_version": "test-version",
        })

        self.original = {
            "response": "def parse_service_config(text):\n    return {}\n",
            "done": True,
            "done_reason": "stop",
        }

        self.fixed = {
            "response": read_fixture(
                ROOT, CASE, "reference.py"
            ).decode("utf-8"),
            "done": True,
            "done_reason": "stop",
        }

        run_prompt_jobs(
            ROOT,
            CATALOG,
            self.plan,
            self.checkpoint,
            coding_only=True,
            identity=self.identity,
            generate=Mock(return_value=self.original),
        )

        record = next(
            row["result"]
            for row in read_job_results(self.checkpoint)
            if row["job_id"] == JOB_ID
        )

        digest = record["candidate_sha256"]

        names = expected_test_names(
            read_fixture(ROOT, CASE, "test_acceptance.py")
        )

        runner = Mock()

        runner.run_reviewed.return_value = {
            "candidate_sha256": digest,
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

        self.acceptance = reviewed_candidate(
            ROOT,
            CATALOG,
            self.checkpoint,
            JOB_ID,
            digest,
            runner=runner,
        )

    def repair(self, generate=None):
        return run_self_repair(
            ROOT,
            CATALOG,
            self.checkpoint,
            self.acceptance,
            self.repaired,
            identity=self.identity,
            generate=(
                generate
                if generate is not None
                else Mock(return_value=self.fixed)
            ),
        )

    def test_repair_feedback(self):
        prepared = prepare_repair(
            ROOT, CATALOG, self.checkpoint, self.acceptance
        )

        self.assertEqual(prepared["status"], "repair_required")
        self.assertIn("Simulated failure feedback.", prepared["prompt"])

    def test_original_checkpoint_preserved(self):
        before = self.checkpoint.read_bytes()

        result = self.repair()

        self.assertEqual(result["status"], "review_required")
        self.assertFalse(result["candidate_executed"])

        self.assertEqual(self.checkpoint.read_bytes(), before)
        self.assertTrue(self.repaired.exists())

    def test_wrong_acceptance_identity(self):
        self.acceptance["candidate_sha256"] = "0" * 64

        generate = Mock()

        with self.assertRaises(RuntimeError):
            self.repair(generate)

        generate.assert_not_called()
        self.assertFalse(self.repaired.exists())

    def test_accepted_candidate_does_not_need_repair(self):
        result = self.acceptance["evaluation"]

        result["accepted"] = True
        result["passed"] = result["total_tests"]
        result["failed"] = 0
        result["exit_code"] = 0

        for row in result["test_results"]:
            row["status"] = "ok"

        generate = Mock()

        report = self.repair(generate)

        self.assertEqual(report["status"], "already_accepted")
        generate.assert_not_called()
        self.assertFalse(self.repaired.exists())

    def test_unchanged_candidate_detected(self):
        result = self.repair(
            Mock(return_value=self.original)
        )

        self.assertEqual(
            result["status"], "unchanged_candidate"
        )

    def test_resource_gate_preserved(self):
        generate = Mock(
            side_effect=ResourceAdmissionError(
                "Insufficient resources."
            )
        )

        result = self.repair(generate)

        self.assertEqual(result["status"], "resource_blocked")

        records = read_job_results(self.repaired)

        self.assertTrue(
            all(row["status"] == "pending" for row in records)
        )

    def test_repaired_candidate_requires_review(self):
        result = self.repair()

        runner = Mock()

        with self.assertRaises(ValueError):
            reviewed_candidate(
                ROOT,
                CATALOG,
                self.repaired,
                JOB_ID,
                "0" * 64,
                runner=runner,
            )

        runner.run_reviewed.assert_not_called()

    def test_inconsistent_acceptance_counts_rejected(self):
        self.acceptance["evaluation"]["passed"] = 15

        with self.assertRaises(RuntimeError):
            self.repair()

        self.assertFalse(self.repaired.exists())

    def test_existing_repair_checkpoint_rejected(self):
        self.repaired.write_bytes(b"existing")

        with self.assertRaises(FileExistsError):
            self.repair()

        self.assertEqual(
            self.repaired.read_bytes(), b"existing"
        )


    def cross_model_repair(
        self,
        *,
        model="devstral-small-2:24b",
        generate=None,
        identity=None,
    ):
        if generate is None:
            generate = Mock(return_value=self.fixed)

        if identity is None:
            identity = Mock(return_value={
                "model": model,
                "digest": "b" * 64,
                "ollama_version": "test-version",
            })

        return run_self_repair(
            ROOT,
            CATALOG,
            self.checkpoint,
            self.acceptance,
            self.repaired,
            repair_model=model,
            identity=identity,
            generate=generate,
        )

    def test_cross_model_identity(self):
        target = "devstral-small-2:24b"
        generate = Mock(return_value=self.fixed)
        before = self.checkpoint.read_bytes()

        result = self.cross_model_repair(
            model=target,
            generate=generate,
        )

        self.assertEqual(
            result["repair_kind"],
            "cross_model_repair",
        )
        self.assertEqual(result["source_model"], PRIMARY_MODEL)
        self.assertEqual(result["repair_model"], target)
        self.assertEqual(result["status"], "review_required")
        self.assertFalse(result["candidate_executed"])

        self.assertEqual(
            generate.call_args.args[0],
            target,
        )

        self.assertIn(
            "Simulated failure feedback.",
            generate.call_args.args[1],
        )

        record = next(
            row["result"]
            for row in read_job_results(self.repaired)
            if row["job_id"] == JOB_ID
        )

        self.assertEqual(record["model"], target)
        self.assertEqual(record["model_identity"]["model"], target)

        self.assertEqual(
            record["repair_parent"]["source_model"],
            PRIMARY_MODEL,
        )

        self.assertEqual(
            self.checkpoint.read_bytes(),
            before,
        )

    def test_cross_model_unsupported_model(self):
        generate = Mock()

        with self.assertRaises(ValueError):
            self.cross_model_repair(
                model="unknown-local-model",
                generate=generate,
            )

        generate.assert_not_called()
        self.assertFalse(self.repaired.exists())

    def test_cross_model_resource_gate(self):
        generate = Mock(
            side_effect=ResourceAdmissionError(
                "Insufficient resources."
            )
        )

        result = self.cross_model_repair(generate=generate)

        self.assertEqual(result["status"], "resource_blocked")
        self.assertFalse(result["generation_started"])
        self.assertFalse(result["candidate_executed"])

        self.assertTrue(
            all(
                row["status"] == "pending"
                for row in read_job_results(self.repaired)
            )
        )

    def test_cross_model_changed_identity(self):
        model = "devstral-small-2:24b"

        identity = Mock(side_effect=[
            {
                "model": model,
                "digest": "b" * 64,
                "ollama_version": "test-version",
            },
            {
                "model": model,
                "digest": "c" * 64,
                "ollama_version": "test-version",
            },
        ])

        with self.assertRaises(RuntimeError):
            self.cross_model_repair(
                model=model,
                identity=identity,
            )

        record = next(
            row for row in read_job_results(self.repaired)
            if row["job_id"] == JOB_ID
        )

        self.assertEqual(record["status"], "failed")

    def test_cross_model_accepted_candidate_skipped(self):
        evaluation = self.acceptance["evaluation"]

        evaluation["accepted"] = True
        evaluation["passed"] = evaluation["total_tests"]
        evaluation["failed"] = 0
        evaluation["exit_code"] = 0

        for row in evaluation["test_results"]:
            row["status"] = "ok"

        generate = Mock()
        identity = Mock()

        report = self.cross_model_repair(
            generate=generate,
            identity=identity,
        )

        self.assertEqual(report["status"], "already_accepted")
        generate.assert_not_called()
        identity.assert_not_called()
        self.assertFalse(self.repaired.exists())


    def route(
        self,
        *,
        snapshots=None,
        generate=None,
        profile="quality-fallback",
        max_attempts=2,
    ):
        from workbench.evaluation_repair_router import route_repair
        from workbench.resource_admission import ResourceSnapshot

        if snapshots is None:
            snapshots = Mock(
                return_value=ResourceSnapshot(30.0, 0.0)
            )

        if generate is None:
            generate = Mock(return_value=self.fixed)

        def identity(model):
            return {
                "model": model,
                "digest": "b" * 64,
                "ollama_version": "test-version",
            }

        return route_repair(
            ROOT,
            CATALOG,
            self.checkpoint,
            self.acceptance,
            self.repaired,
            profile=profile,
            max_attempts=max_attempts,
            snapshot_reader=snapshots,
            identity=identity,
            generate=generate,
        )

    def test_router_selects_alternative(self):
        generate = Mock(return_value=self.fixed)

        result = self.route(generate=generate)

        self.assertEqual(result["status"], "review_required")
        self.assertEqual(
            result["selected_model"],
            "devstral-small-2:24b",
        )
        self.assertEqual(result["attempt_count"], 1)
        self.assertEqual(result["generation_count"], 1)
        self.assertFalse(result["candidate_executed"])
        self.assertFalse(result["escalation_required"])

        self.assertEqual(
            generate.call_args.args[0],
            "devstral-small-2:24b",
        )

    def test_router_all_resources_blocked(self):
        from workbench.resource_admission import ResourceSnapshot

        generate = Mock()

        result = self.route(
            snapshots=Mock(
                return_value=ResourceSnapshot(1.0, 0.0)
            ),
            generate=generate,
        )

        self.assertEqual(result["status"], "resource_blocked")
        self.assertEqual(result["attempt_count"], 0)
        self.assertEqual(result["generation_count"], 0)
        self.assertTrue(result["escalation_required"])

        generate.assert_not_called()

    def test_router_skips_blocked_alternative(self):
        from workbench.resource_admission import ResourceSnapshot

        generate = Mock(return_value=self.fixed)

        result = self.route(
            snapshots=Mock(side_effect=[
                ResourceSnapshot(1.0, 0.0),
                ResourceSnapshot(30.0, 0.0),
            ]),
            generate=generate,
        )

        self.assertEqual(
            result["selected_model"],
            "qwen3-coder:30b-a3b-q4_K_M",
        )

        self.assertFalse(result["decisions"][0]["admitted"])
        self.assertTrue(result["decisions"][1]["admitted"])
        self.assertEqual(result["generation_count"], 1)

    def test_router_switches_after_invalid_candidate(self):
        generate = Mock(side_effect=[
            {
                "response": "Incomplete response",
                "done": True,
                "done_reason": "length",
            },
            self.fixed,
        ])

        result = self.route(generate=generate)

        self.assertEqual(result["attempt_count"], 2)

        self.assertEqual(
            result["attempts"][0]["status"],
            "invalid_candidate",
        )

        self.assertEqual(
            result["selected_model"],
            "qwen3-coder:30b-a3b-q4_K_M",
        )

        self.assertEqual(result["status"], "review_required")
        self.assertFalse(result["candidate_executed"])

    def test_router_accepted_candidate_skipped(self):
        evaluation = self.acceptance["evaluation"]

        evaluation["accepted"] = True
        evaluation["passed"] = evaluation["total_tests"]
        evaluation["failed"] = 0
        evaluation["exit_code"] = 0

        for row in evaluation["test_results"]:
            row["status"] = "ok"

        generate = Mock()
        snapshots = Mock()

        result = self.route(
            generate=generate,
            snapshots=snapshots,
        )

        self.assertEqual(result["status"], "already_accepted")
        self.assertEqual(result["attempt_count"], 0)

        generate.assert_not_called()
        snapshots.assert_not_called()

    def test_router_no_alternative_model(self):
        generate = Mock()
        snapshots = Mock()

        result = self.route(
            profile="quality",
            generate=generate,
            snapshots=snapshots,
        )

        self.assertEqual(
            result["status"],
            "no_alternative_model",
        )

        self.assertTrue(result["escalation_required"])

        generate.assert_not_called()
        snapshots.assert_not_called()


    def combined_report_entries(self):
        evidence = self.checkpoint.parent / "acceptance.json"

        evidence.write_text(
            json.dumps(self.acceptance),
            encoding="utf-8",
        )

        return [{
            "checkpoint": str(self.checkpoint),
            "dataset_kind": "simulation",
            "acceptances": [str(evidence)],
        }]

    def combined_report(self, entries):
        from workbench.evaluation_quality_report import (
            build_combined_report,
        )

        return build_combined_report(ROOT, CATALOG, entries)

    def test_combined_report_verified_acceptance(self):
        entries = self.combined_report_entries()
        before = self.checkpoint.read_bytes()

        report = self.combined_report(entries)

        group = report["quality_groups"][0]

        self.assertEqual(group["evaluated_candidates"], 1)
        self.assertEqual(group["accepted_candidates"], 0)
        self.assertEqual(group["passed_tests"], 0)
        self.assertEqual(group["total_tests"], 15)

        self.assertEqual(self.checkpoint.read_bytes(), before)

    def test_combined_report_rejects_bad_evidence(self):
        self.acceptance["candidate_sha256"] = "0" * 64

        with self.assertRaises(RuntimeError):
            self.combined_report(
                self.combined_report_entries()
            )

    def test_combined_report_links_repair(self):
        self.repair()

        entries = self.combined_report_entries()

        entries.append({
            "checkpoint": str(self.repaired),
            "dataset_kind": "simulation",
            "acceptances": [],
        })

        report = self.combined_report(entries)

        phases = {
            group["phase"]: group
            for group in report["quality_groups"]
        }

        self.assertEqual(
            phases["self_repair"]["completed_candidates"],
            1,
        )

        self.assertEqual(
            phases["self_repair"]["evaluated_candidates"],
            0,
        )

        self.assertEqual(
            phases["initial"]["total_tests"],
            15,
        )

    def test_combined_report_missing_repair_parent(self):
        self.repair()

        with self.assertRaises(RuntimeError):
            self.combined_report([{
                "checkpoint": str(self.repaired),
                "dataset_kind": "simulation",
                "acceptances": [],
            }])

    def test_combined_report_rejects_false_live_label(self):
        entries = self.combined_report_entries()
        entries[0]["dataset_kind"] = "live"

        with self.assertRaises(ValueError):
            self.combined_report(entries)


    def pipeline_generator(self):
        prompt = {
            "response": "Simulated prompt response.",
            "done": True,
            "done_reason": "stop",
        }

        return Mock(
            side_effect=[prompt, prompt, prompt, self.fixed]
        )

    def pipeline(self, **kwargs):
        from workbench.evaluation_pipeline import run_pipeline

        options = {
            "identity": self.identity,
            "dataset_kind": "simulation",
        }

        options.update(kwargs)

        return run_pipeline(
            ROOT,
            CATALOG,
            PRIMARY_MODEL,
            "quick",
            self.repaired,
            **options,
        )

    def test_pipeline_quick_generation(self):
        generator = self.pipeline_generator()

        result = self.pipeline(
            run=True,
            generate=generator,
        )

        self.assertEqual(result["executions_this_run"], 4)
        self.assertEqual(result["progress"]["completed"], 4)
        self.assertEqual(len(result["pending_review"]), 1)

        self.assertFalse(
            result["pending_review"][0]["candidate_executed"]
        )

        self.assertEqual(generator.call_count, 4)

    def test_pipeline_checkpoint_resume(self):
        generator = self.pipeline_generator()

        first = self.pipeline(
            run=True,
            max_jobs=2,
            generate=generator,
        )

        self.assertEqual(first["progress"]["completed"], 2)

        second = self.pipeline(
            run=True,
            max_jobs=2,
            generate=generator,
        )

        self.assertEqual(second["progress"]["completed"], 4)
        self.assertEqual(generator.call_count, 4)

        records = read_job_results(
            self.repaired / "checkpoint.sqlite3"
        )

        self.assertTrue(
            all(row["attempts"] == 1 for row in records)
        )

    def test_pipeline_rejects_wrong_approval(self):
        self.pipeline(
            run=True,
            generate=self.pipeline_generator(),
        )

        runner = Mock()

        with self.assertRaises(ValueError):
            self.pipeline(
                approvals=[(JOB_ID, "0" * 64)],
                runner=runner,
            )

        runner.run_reviewed.assert_not_called()

    def test_pipeline_acceptance_and_reuse(self):
        result = self.pipeline(
            run=True,
            generate=self.pipeline_generator(),
        )

        digest = result["pending_review"][0]["candidate_sha256"]

        names = expected_test_names(
            read_fixture(
                ROOT,
                CASE,
                "test_acceptance.py",
            )
        )

        runner = Mock()

        runner.run_reviewed.return_value = {
            "candidate_sha256": digest,
            "accepted": True,
            "total_tests": len(names),
            "passed": len(names),
            "failed": 0,
            "errors": 0,
            "exit_code": 0,
            "test_results": [
                {"test": name, "status": "ok"}
                for name in names
            ],
            "output": "Simulated acceptance.",
        }

        generate = Mock()

        accepted = self.pipeline(
            approvals=[(JOB_ID, digest)],
            runner=runner,
            generate=generate,
        )

        self.assertEqual(accepted["pending_review"], [])
        self.assertEqual(accepted["repair_required"], [])
        self.assertEqual(
            accepted["quality"][0]["passed_tests"],
            15,
        )

        self.pipeline(
            approvals=[(JOB_ID, digest)],
            runner=runner,
            generate=generate,
        )

        self.assertEqual(runner.run_reviewed.call_count, 1)
        generate.assert_not_called()

    def test_pipeline_resource_block(self):
        generator = Mock(
            side_effect=ResourceAdmissionError(
                "Insufficient resources."
            )
        )

        result = self.pipeline(
            run=True,
            generate=generator,
        )

        self.assertEqual(result["progress"]["pending"], 4)
        self.assertEqual(result["executions_this_run"], 0)

        self.assertEqual(
            result["generation_runs"][0]["stop_reason"],
            "resource_blocked",
        )

        self.assertEqual(generator.call_count, 1)

    def test_pipeline_separate_generation_and_approval(self):
        generate = Mock()

        with self.assertRaises(ValueError):
            self.pipeline(
                run=True,
                approvals=[(JOB_ID, "0" * 64)],
                generate=generate,
            )

        generate.assert_not_called()


    def pipeline_runner(self, digest, accepted):
        evaluation = copy.deepcopy(
            self.acceptance["evaluation"]
        )

        evaluation["candidate_sha256"] = digest

        if accepted:
            evaluation["accepted"] = True
            evaluation["passed"] = evaluation["total_tests"]
            evaluation["failed"] = 0
            evaluation["errors"] = 0
            evaluation["exit_code"] = 0

            for row in evaluation["test_results"]:
                row["status"] = "ok"

        runner = Mock()
        runner.run_reviewed.return_value = evaluation
        return runner

    def initialize_failed_pipeline(self):
        prompt = {
            "response": "Simulated prompt response.",
            "done": True,
            "done_reason": "stop",
        }

        result = self.pipeline(
            run=True,
            generate=Mock(
                side_effect=[
                    prompt, prompt, prompt, self.original
                ]
            ),
        )

        digest = result["pending_review"][0]["candidate_sha256"]

        return self.pipeline(
            approvals=[(JOB_ID, digest)],
            runner=self.pipeline_runner(digest, False),
        )

    def test_pipeline_self_repair_approval(self):
        initial = self.initialize_failed_pipeline()

        self.assertEqual(initial["repair_required"], [JOB_ID])

        repaired = self.pipeline(
            repair_job=JOB_ID,
            generate=Mock(return_value=self.fixed),
        )

        candidate = repaired["pending_repair_review"][0]

        runner = self.pipeline_runner(
            candidate["candidate_sha256"],
            True,
        )

        accepted = self.pipeline(
            repair_approval=(
                candidate["repair_id"],
                candidate["candidate_sha256"],
            ),
            runner=runner,
        )

        self.assertEqual(accepted["repair_required"], [])
        self.assertEqual(accepted["pending_repair_review"], [])

        self.assertTrue(
            accepted["repair_history"][0]["accepted"]
        )

    def test_pipeline_repair_wrong_hash(self):
        self.initialize_failed_pipeline()

        repaired = self.pipeline(
            repair_job=JOB_ID,
            generate=Mock(return_value=self.fixed),
        )

        candidate = repaired["pending_repair_review"][0]
        runner = Mock()

        with self.assertRaises(ValueError):
            self.pipeline(
                repair_approval=(
                    candidate["repair_id"],
                    "0" * 64,
                ),
                runner=runner,
            )

        runner.run_reviewed.assert_not_called()

    def test_pipeline_repair_does_not_repeat_pending(self):
        self.initialize_failed_pipeline()

        generate = Mock(return_value=self.fixed)

        self.pipeline(
            repair_job=JOB_ID,
            generate=generate,
        )

        self.pipeline(
            repair_job=JOB_ID,
            generate=generate,
        )

        self.assertEqual(generate.call_count, 1)

    def test_pipeline_cross_model_fallback(self):
        from workbench.resource_admission import ResourceSnapshot

        self.initialize_failed_pipeline()

        def identity(model):
            return {
                "model": model,
                "digest": (
                    "a" * 64
                    if model == PRIMARY_MODEL
                    else "b" * 64
                ),
                "ollama_version": "test-version",
            }

        generate = Mock(side_effect=[
            {
                "response": "Incomplete repair",
                "done": True,
                "done_reason": "length",
            },
            self.fixed,
        ])

        result = self.pipeline(
            repair_job=JOB_ID,
            identity=identity,
            generate=generate,
            snapshot_reader=Mock(
                return_value=ResourceSnapshot(30.0, 0.0)
            ),
        )

        self.assertEqual(generate.call_count, 2)

        self.assertEqual(
            generate.call_args_list[1].args[0],
            "devstral-small-2:24b",
        )

        candidate = result["pending_repair_review"][0]

        self.assertTrue(
            candidate["repair_id"].endswith("@route-1")
        )

        self.assertFalse(candidate["candidate_executed"])


if __name__ == "__main__":
    unittest.main()
