
import unittest

from workbench.evaluation_cross_model import compare_model_reports


def report(model, count=1, speed=10):
    return {
        "schema_version": 1,
        "model": model,
        "profile": "quick",
        "catalog_sha256": "a" * 64,
        "dataset_kind": "live",
        "jobs": [
            {
                "job_id": f"job-{index}",
                "status": "completed",
                "answer_complete": True,
                "generation_speed": speed,
                "client_seconds": 1,
                "generated_tokens": 10,
            }
            for index in range(count)
        ],
    }


class FinalQualityTests(unittest.TestCase):

    def test_unhashable_status_list(self):
        left = report("left")
        right = report("right")

        left["jobs"][0]["status"] = ["completed"]

        with self.assertRaises(ValueError):
            compare_model_reports(left, right)

    def test_unhashable_status_dict(self):
        left = report("left")
        right = report("right")

        left["jobs"][0]["status"] = {
            "status": "completed"
        }

        with self.assertRaises(ValueError):
            compare_model_reports(left, right)

    def test_invalid_numeric_status(self):
        left = report("left")
        right = report("right")

        left["jobs"][0]["status"] = 1

        with self.assertRaises(ValueError):
            compare_model_reports(left, right)

    def test_float_schema_version(self):
        left = report("left")
        right = report("right")

        left["schema_version"] = 1.0

        with self.assertRaises(ValueError):
            compare_model_reports(left, right)

    def test_large_finite_metric_mean(self):
        left = report("left", count=2, speed=1e308)
        right = report("right", count=2, speed=1e308)

        result = compare_model_reports(left, right)
        metric = result["metrics"]["generation_speed"]

        self.assertEqual(metric["pairs"], 2)
        self.assertEqual(metric["left_mean"], 1e308)
        self.assertEqual(metric["right_mean"], 1e308)
        self.assertEqual(metric["delta"], 0)

    def test_unrepresentable_integer_metric(self):
        large = 10 ** 400

        left = report("left", speed=large)
        right = report("right", speed=large)

        result = compare_model_reports(left, right)
        metric = result["metrics"]["generation_speed"]

        self.assertEqual(metric["pairs"], 0)
        self.assertIsNone(metric["left_mean"])
        self.assertIsNone(metric["right_mean"])
        self.assertIsNone(metric["delta"])
