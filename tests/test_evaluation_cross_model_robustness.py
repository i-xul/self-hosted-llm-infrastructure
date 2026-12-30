
import unittest

from workbench.evaluation_cross_model import compare_model_reports


def report(model):
    return {
        "schema_version": 1,
        "dataset_kind": "live",
        "profile": "quick",
        "catalog_sha256": "a" * 64,
        "model": model,
        "jobs": [],
    }


class AdditionalRobustnessTests(unittest.TestCase):

    def setUp(self):
        self.left = report("model-a")
        self.right = report("model-b")

    def test_boolean_schema_version(self):
        self.left["schema_version"] = True

        with self.assertRaises(ValueError):
            compare_model_reports(self.left, self.right)

    def test_whitespace_model_name(self):
        self.left["model"] = "   "

        with self.assertRaises(ValueError):
            compare_model_reports(self.left, self.right)

    def test_whitespace_job_identifier(self):
        self.left["jobs"] = [{"job_id": "   "}]

        with self.assertRaises(ValueError):
            compare_model_reports(self.left, self.right)

    def test_unhashable_dataset_kind(self):
        self.left["dataset_kind"] = ["live"]

        with self.assertRaises(ValueError):
            compare_model_reports(self.left, self.right)

    def test_missing_status(self):
        self.left["jobs"] = [{"job_id": "example"}]

        with self.assertRaises(ValueError):
            compare_model_reports(self.left, self.right)
