"""Unified evaluation catalog and planning tests."""

import tempfile
import unittest
from pathlib import Path

from workbench.evaluation_catalog import (
    build_catalog,
    build_plan,
    catalog_digest,
    verify_catalog,
)


class EvaluationCatalogTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.root = Path(self.temp.name)

        prompts = self.root / "benchmarks/prompts"
        prompts.mkdir(parents=True)

        for name in (
            "finnish",
            "python",
            "reasoning",
            "summarization",
        ):
            (prompts / f"{name}.md").write_text(
                f"Test prompt: {name}",
                encoding="utf-8",
            )

        task = self.root / "workbench/tasks/example"
        task.mkdir(parents=True)

        (task / "task.md").write_text(
            "Example task",
            encoding="utf-8",
        )

        (task / "test_acceptance.py").write_text(
            "assert True",
            encoding="utf-8",
        )

        self.catalog = build_catalog(self.root)

    def test_existing_cases_discovered(self):
        self.assertEqual(len(self.catalog["cases"]), 5)

    def test_catalog_integrity(self):
        self.assertTrue(
            verify_catalog(self.root, self.catalog)
        )

    def test_changed_fixture_detected(self):
        path = self.root / "benchmarks/prompts/finnish.md"
        path.write_text("Changed prompt", encoding="utf-8")

        with self.assertRaises(RuntimeError):
            verify_catalog(self.root, self.catalog)

    def test_quick_profile(self):
        plan = build_plan(
            self.root, self.catalog, "test-model", "quick"
        )

        self.assertEqual(plan["job_count"], 4)
        self.assertEqual(plan["conditional_jobs"], 0)

    def test_standard_profile(self):
        plan = build_plan(
            self.root, self.catalog, "test-model", "standard"
        )

        self.assertEqual(plan["job_count"], 5)

    def test_full_profile_repeats_and_thinking(self):
        plan = build_plan(
            self.root, self.catalog, "test-model", "full"
        )

        self.assertEqual(plan["job_count"], 18)
        self.assertEqual(plan["conditional_jobs"], 3)

    def test_invalid_profile_rejected(self):
        with self.assertRaises(ValueError):
            build_plan(
                self.root, self.catalog, "test-model", "unknown"
            )

    def test_catalog_digest_reproducible(self):
        other = build_catalog(self.root)

        self.assertEqual(
            catalog_digest(self.catalog),
            catalog_digest(other),
        )

    def test_planning_never_performs_inference(self):
        plan = build_plan(
            self.root, self.catalog, "test-model", "full"
        )

        self.assertEqual(plan["inference_requests"], 0)
        self.assertEqual(plan["cloud_api_requests"], 0)
        self.assertEqual(plan["status"], "planned")

    def test_path_escape_rejected(self):
        self.catalog["cases"][0]["files"][0]["path"] = "../outside.md"

        with self.assertRaises(ValueError):
            verify_catalog(self.root, self.catalog)


if __name__ == "__main__":
    unittest.main()
