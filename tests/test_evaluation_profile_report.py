"""Offline profile reporting tests using the versioned benchmark catalog."""

import copy
import json
import tempfile
import unittest
from pathlib import Path

from workbench.evaluation_catalog import build_plan
from workbench.evaluation_checkpoint import initialize_checkpoint, claim_next_job, finish_job
from workbench.evaluation_coding import (
    coding_candidate_metadata, expected_test_names, read_fixture, sha256,
)
from workbench.evaluation_multifile import CASE_ID, format_bundle
from workbench.evaluation_repair import digest_json
from workbench.evaluation_report import read_checkpoint
from workbench.evaluation_profile_report import build_profile_report, render_markdown

ROOT = Path(__file__).resolve().parents[1]
CATALOG = json.loads((ROOT / "workbench/evaluation_catalog.json").read_text(encoding="utf-8"))
MODEL = "simulation:8b"
IDENTITY = {"model": MODEL, "digest": "a" * 64, "ollama_version": "simulation"}
BINDING = {"qualification_sha256": "b" * 64, "tokenizer_sha256": "c" * 64, "gguf_sha256": "d" * 64}


class ProfileReportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)

    def plan(self, profile):
        return {
            **build_plan(ROOT, CATALOG, MODEL, profile),
            "model_identity": IDENTITY,
            "execution_settings": {"tokenizer_binding": BINDING},
        }

    def complete(self, path, job, *, value=1, repair_parent=None, mismatch=False):
        self.assertEqual(claim_next_job(path, eligible_job_ids={job["job_id"]}), job)
        answer = f"VALUE = {value}"
        if job["case_id"] == CASE_ID:
            answer = format_bundle({
                "policy.py": answer.encode(), "health_report.py": b"import policy",
            })
        response = {
            "done": True, "done_reason": "stop", "response": answer,
            "prompt_eval_count": 100, "eval_count": 20, "eval_duration": 500_000_000,
            "input_token_measurement": {
                **BINDING, "tokens": 100, "ollama_prompt_tokens": 101 if mismatch else 100,
                "exact_match": True, "margin": 256, "input_bound": 356,
            },
        }
        result = {
            "model": MODEL, "model_identity": IDENTITY, "job": job,
            "answer_complete": True, "quality_status": "manual_review_required",
            "client_duration_seconds": 1.0, "response": response,
        }
        if job["kind"] == "coding":
            result.update(coding_candidate_metadata(response, job["case_id"]))
        if repair_parent:
            result.update(repair_kind="self_repair", repair_parent=repair_parent)
        finish_job(path, job["job_id"], result)
        return result

    def simulate(self, profile, *, execute=True, thinking=False):
        path = self.directory / f"{profile}.sqlite3"
        plan = self.plan(profile)
        initialize_checkpoint(path, plan)
        if execute:
            for job in plan["jobs"]:
                if not job["thinking"] or thinking:
                    self.complete(path, job)
        return path

    def receipt(self, path, job_id, *, failures=1):
        plan, digest, records = read_checkpoint(path)
        record = next(r for r in records if r["job_id"] == job_id)
        job = record["job"]
        candidate = record["result"]["candidate_sha256"]
        case = next(c for c in CATALOG["cases"] if c["id"] == job["case_id"])
        source = read_fixture(ROOT, case, "test_acceptance.py")
        names = expected_test_names(source)
        return {
            "job_id": job_id, "checkpoint_plan_sha256": digest,
            "model": MODEL, "model_identity": IDENTITY,
            "candidate_sha256": candidate, "candidate_executed": True,
            "acceptance_tests_sha256": sha256(source), "cloud_api_requests": 0,
            "evaluation": {
                "execution_environment": "docker", "candidate_sha256": candidate,
                "total_tests": len(names), "passed": len(names) - failures,
                "failed": failures, "errors": 0, "accepted": failures == 0,
                "exit_code": 1 if failures else 0,
                "test_results": [{"test": name, "status": "FAIL" if i < failures else "ok"}
                                 for i, name in enumerate(names)],
            },
        }

    def report(self, path, **kwargs):
        return build_profile_report(ROOT, CATALOG, path, dataset_kind="simulation", **kwargs)

    def test_quick(self):
        path = self.simulate("quick")
        report = self.report(path)
        self.assertEqual(report["progress"]["completed"], 4)
        self.assertEqual(report["progress"]["exact_tokenizer_matches"], 4)

    def test_standard(self):
        path = self.simulate("standard")
        report = self.report(path)
        self.assertEqual(report["progress"]["completed"], 13)
        self.assertEqual(report["progress"]["total_generated_tokens"], 260)
        self.assertEqual(report["progress"]["coding_reviewed"], 0)
        self.assertEqual(len(report["groups"]), 13)

    def test_full_pending_thinking(self):
        path = self.simulate("full")
        digest = sha256(path.read_bytes())
        report = self.report(path)
        self.assertEqual(report["progress"]["total"], 51)
        self.assertEqual(report["progress"]["completed"], 39)
        self.assertEqual(report["progress"]["pending"], 12)
        self.assertEqual(report["conditional_jobs"]["pending"], 12)
        self.assertEqual(report["progress"]["skipped"], 0)
        self.assertEqual(report["groups"]["prompt:reasoning:on"]["completed"], 0)
        self.assertEqual(sha256(path.read_bytes()), digest)
        self.assertIn("Conditional jobs pending: 12", render_markdown(report))

    def test_full_all_simulated(self):
        report = self.report(self.simulate("full", thinking=True))
        self.assertEqual(report["progress"]["completed"], 51)
        self.assertEqual(report["conditional_jobs"]["completed"], 12)
        self.assertEqual(report["groups"]["prompt:reasoning:on"]["completed"], 3)

    def test_no_completed_jobs(self):
        report = self.report(self.simulate("standard", execute=False))
        self.assertIsNone(report["progress"]["total_generated_tokens"])
        self.assertIsNone(report["progress"]["generation_speed"]["mean"])

    def test_completed_and_failed_are_distinct(self):
        path = self.simulate("standard", execute=False)
        plan = self.plan("standard")
        self.complete(path, plan["jobs"][0])
        job = claim_next_job(path)
        finish_job(path, job["job_id"], {"error": "simulated failure"}, status="failed")
        report = self.report(path)
        self.assertEqual(report["progress"]["completed"], 1)
        self.assertEqual(report["progress"]["failed"], 1)
        self.assertEqual(report["progress"]["pending"], 11)

    def test_unqualified_tokenizer_is_not_exact(self):
        path = self.directory / "unqualified.sqlite3"
        plan = self.plan("quick")
        plan["execution_settings"] = {}
        initialize_checkpoint(path, plan)
        job = claim_next_job(path)
        finish_job(path, job["job_id"], {
            "model": MODEL, "model_identity": IDENTITY, "job": job,
            "answer_complete": False, "quality_status": "manual_review_required",
            "response": {"done": True, "done_reason": "length",
                         "response": "partial", "prompt_eval_count": 10},
        })
        report = self.report(path)
        self.assertEqual(report["progress"]["completed"], 1)
        self.assertEqual(report["progress"]["complete_answers"], 0)
        self.assertEqual(report["progress"]["exact_tokenizer_matches"], 0)
        self.assertIsNone(report["progress"]["total_generated_tokens"])

    def test_checkpoint_catalog_mismatch(self):
        plan = self.plan("standard")
        plan["catalog_sha256"] = "e" * 64
        path = self.directory / "wrong.sqlite3"
        initialize_checkpoint(path, plan)
        with self.assertRaises(ValueError):
            self.report(path)

    def test_receipt_wrong_exit_code(self):
        path = self.simulate("standard")
        receipt = self.receipt(path, CASE_ID + ":r1:off")
        receipt["evaluation"]["exit_code"] = 0
        with self.assertRaises(ValueError):
            self.report(path, acceptance=[receipt])

    def test_tokenizer_mismatch(self):
        path = self.simulate("standard", execute=False)
        self.complete(path, self.plan("standard")["jobs"][0], mismatch=True)
        with self.assertRaises(ValueError):
            self.report(path)

    def test_multifile_acceptance(self):
        path = self.simulate("standard")
        receipt = self.receipt(path, CASE_ID + ":r1:off", failures=0)
        report = self.report(path, acceptance=[receipt])
        self.assertEqual(report["progress"]["coding_reviewed"], 1)
        self.assertEqual(report["progress"]["coding_accepted"], 1)

    def test_wrong_receipt(self):
        path = self.simulate("standard")
        receipt = self.receipt(path, CASE_ID + ":r1:off")
        for field in ("candidate_sha256", "checkpoint_plan_sha256", "acceptance_tests_sha256"):
            broken = {**receipt, field: "e" * 64}
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.report(path, acceptance=[broken])

    def test_duplicate_receipt(self):
        path = self.simulate("quick")
        receipt = self.receipt(path, "coding:service-config-validation:r1:off")
        with self.assertRaises(ValueError):
            self.report(path, acceptance=[receipt, receipt])

    def repair_fixture(self):
        path = self.simulate("full")
        plan, digest, records = read_checkpoint(path)
        job = next(item["job"] for item in records
                   if item["job_id"] == CASE_ID + ":r2:off")
        original = self.receipt(path, job["job_id"])
        parent = {
            "job_id": job["job_id"], "checkpoint_plan_sha256": digest,
            "acceptance_sha256": digest_json(original),
            "candidate_sha256": original["candidate_sha256"],
            "source_model": MODEL, "source_model_identity": IDENTITY,
            "passed": original["evaluation"]["passed"],
            "total_tests": original["evaluation"]["total_tests"],
        }
        repair = self.directory / "repair.sqlite3"
        initialize_checkpoint(repair, plan)
        self.complete(repair, job, value=2, repair_parent=parent)
        return path, original, repair, self.receipt(repair, job["job_id"], failures=0)

    def test_full_repair(self):
        path, original, repair, receipt = self.repair_fixture()
        report = self.report(path, acceptance=[original], repairs=[(repair, receipt)])
        self.assertEqual(report["repair_summary"]["gained_tests"], 1)
        self.assertEqual(report["repair_summary"]["fully_accepted"], 1)
        self.assertEqual(report["self_repairs"][0]["job_id"], CASE_ID + ":r2:off")

    def test_unreviewed_repair(self):
        path, original, repair, _ = self.repair_fixture()
        report = self.report(path, acceptance=[original], repairs=[(repair, None)])
        self.assertEqual(report["repair_summary"]["generated"], 1)
        self.assertEqual(report["repair_summary"]["evaluated"], 0)

    def test_wrong_repair_parent(self):
        path, original, repair, receipt = self.repair_fixture()
        broken = copy.deepcopy(original)
        broken["note"] = "different receipt"
        with self.assertRaises(ValueError):
            self.report(path, acceptance=[broken], repairs=[(repair, receipt)])


if __name__ == "__main__":
    unittest.main()
