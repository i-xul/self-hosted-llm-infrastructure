
import copy
import math
import unittest

from workbench.evaluation_cross_model import compare_model_reports


def job(name, speed=10, seconds=4, tokens=100, **extra):
    result = {
        "job_id": name,
        "status": "completed",
        "answer_complete": True,
        "generation_speed": speed,
        "client_seconds": seconds,
        "generated_tokens": tokens,
    }
    result.update(extra)
    return result


def report(model, jobs=None):
    return {
        "schema_version": 1,
        "dataset_kind": "live",
        "profile": "quick",
        "catalog_sha256": "a" * 64,
        "model": model,
        "jobs": [] if jobs is None else jobs,
    }


class CrossModelTests(unittest.TestCase):

    def setUp(self):
        self.left = report("model-a", [job("a"), job("b")])
        self.right = report("model-b", [
            job("b", 30, 2, 200),
            job("a", 20, 6, 300),
        ])

    def compare(self):
        return compare_model_reports(self.left, self.right)

    def test_exact_output_keys(self):
        self.assertEqual(set(self.compare()), {
            "left_model", "right_model", "profile",
            "dataset_kind", "paired_jobs", "paired_job_ids",
            "left_complete_answers", "right_complete_answers",
            "metrics",
        })

    def test_identity(self):
        result = self.compare()
        self.assertEqual(result["left_model"], "model-a")
        self.assertEqual(result["right_model"], "model-b")
        self.assertEqual(result["profile"], "quick")
        self.assertEqual(result["dataset_kind"], "live")

    def test_pairs(self):
        result = self.compare()
        self.assertEqual(result["paired_jobs"], 2)
        self.assertEqual(result["paired_job_ids"], ["a", "b"])

    def test_speed(self):
        self.assertEqual(
            self.compare()["metrics"]["generation_speed"],
            {
                "pairs": 2,
                "left_mean": 10,
                "right_mean": 25,
                "delta": 15,
            },
        )

    def test_seconds(self):
        metric = self.compare()["metrics"]["client_seconds"]
        self.assertEqual(metric["delta"], 0)

    def test_tokens(self):
        metric = self.compare()["metrics"]["generated_tokens"]
        self.assertEqual(metric["right_mean"], 250)

    def test_unmatched(self):
        self.right["jobs"].append(job("other", 9999))
        self.assertEqual(self.compare()["paired_jobs"], 2)

    def test_pending(self):
        self.left["jobs"][0]["status"] = "pending"
        self.assertEqual(self.compare()["paired_job_ids"], ["b"])

    def test_skipped(self):
        self.right["jobs"][0]["status"] = "skipped"
        self.assertEqual(self.compare()["paired_job_ids"], ["a"])

    def test_failed(self):
        self.left["jobs"][0]["status"] = "failed"
        self.assertEqual(self.compare()["paired_jobs"], 1)

    def test_running(self):
        self.right["jobs"][1]["status"] = "running"
        self.assertEqual(self.compare()["paired_jobs"], 1)

    def test_answer_counts(self):
        self.left["jobs"][0]["answer_complete"] = False
        result = self.compare()
        self.assertEqual(result["left_complete_answers"], 1)
        self.assertEqual(result["right_complete_answers"], 2)

    def test_strict_answer_boolean(self):
        self.left["jobs"][0]["answer_complete"] = 1
        self.assertEqual(self.compare()["left_complete_answers"], 1)

    def test_missing_metric(self):
        del self.left["jobs"][0]["generation_speed"]
        metric = self.compare()["metrics"]["generation_speed"]
        self.assertEqual(metric["pairs"], 1)
        self.assertEqual(metric["right_mean"], 30)

    def test_none_metric(self):
        self.right["jobs"][0]["client_seconds"] = None
        self.assertEqual(
            self.compare()["metrics"]["client_seconds"]["pairs"], 1
        )

    def test_invalid_metrics(self):
        for value in (True, False, -1, math.nan, math.inf, "10"):
            with self.subTest(value=value):
                self.left["jobs"][0]["generation_speed"] = value
                metric = self.compare()["metrics"]["generation_speed"]
                self.assertEqual(metric["pairs"], 1)

    def test_zero_metric(self):
        self.left["jobs"][0]["generation_speed"] = 0
        self.assertEqual(
            self.compare()["metrics"]["generation_speed"]["pairs"], 2
        )

    def test_empty(self):
        self.left["jobs"] = []
        result = self.compare()
        self.assertEqual(result["paired_jobs"], 0)
        self.assertEqual(result["paired_job_ids"], [])
        self.assertEqual(result["left_complete_answers"], 0)

        for metric in result["metrics"].values():
            self.assertEqual(metric["pairs"], 0)
            self.assertIsNone(metric["left_mean"])
            self.assertIsNone(metric["right_mean"])
            self.assertIsNone(metric["delta"])

    def test_duplicate_job(self):
        self.left["jobs"].append(job("a"))
        with self.assertRaises(ValueError):
            self.compare()

    def test_empty_job_id(self):
        self.left["jobs"][0]["job_id"] = ""
        with self.assertRaises(ValueError):
            self.compare()

    def test_invalid_jobs_type(self):
        self.left["jobs"] = {}
        with self.assertRaises(ValueError):
            self.compare()

    def test_invalid_job_entry(self):
        self.right["jobs"] = [None]
        with self.assertRaises(ValueError):
            self.compare()

    def test_incompatible_reports(self):
        for key, value in (
            ("schema_version", 2),
            ("profile", "full"),
            ("catalog_sha256", "b" * 64),
            ("dataset_kind", "simulation"),
            ("model", "model-a"),
            ("model", ""),
        ):
            with self.subTest(key=key):
                right = copy.deepcopy(self.right)
                right[key] = value
                with self.assertRaises(ValueError):
                    compare_model_reports(self.left, right)

    def test_unspecified_dataset(self):
        self.left["dataset_kind"] = "unspecified"
        self.right["dataset_kind"] = "unspecified"
        with self.assertRaises(ValueError):
            self.compare()

    def test_simulation(self):
        self.left["dataset_kind"] = "simulation"
        self.right["dataset_kind"] = "simulation"
        self.assertEqual(self.compare()["paired_jobs"], 2)

    def test_non_dictionary(self):
        with self.assertRaises(ValueError):
            compare_model_reports(None, self.right)

    def test_negative_delta(self):
        result = compare_model_reports(self.right, self.left)
        self.assertEqual(
            result["metrics"]["generation_speed"]["delta"], -15
        )

    def test_rounding(self):
        self.left["jobs"] = [job("x", 1.2344)]
        self.right["jobs"] = [job("x", 1.2346)]
        result = self.compare()["metrics"]["generation_speed"]
        self.assertEqual(result["left_mean"], 1.234)
        self.assertEqual(result["right_mean"], 1.235)
        self.assertEqual(result["delta"], 0.0)

    def test_no_mutation(self):
        left = copy.deepcopy(self.left)
        right = copy.deepcopy(self.right)
        self.compare()
        self.assertEqual(self.left, left)
        self.assertEqual(self.right, right)
