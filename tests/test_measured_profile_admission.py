"""Regression tests for measured-profile shadow admission."""

import unittest

from unittest.mock import patch

from workbench.measured_profile_admission import (
    evaluate_measured_admission,
)

from workbench.resource_admission import MODEL_ESTIMATES


class MeasuredProfileAdmissionTests(unittest.TestCase):

    def setUp(self):
        self.model = "example:8b"

        self.snapshot = {
            "gpu_name": "AMD Radeon RX 7800 XT",
            "gpu_capacity_gib": 15.8,
        }

        self.identity = {
            "model": self.model,
            "digest": "a" * 64,
            "ollama_version": "test-version",
        }

        self.profile = {
            "status": "profile_candidate",
            "production_admitted": False,
            "admission_granted": False,
            "qualification": "diagnostic_workload_only",
            "digest": "a" * 64,
            "ollama_version": "test-version",
            "gpu_name": self.snapshot["gpu_name"],
            "gpu_capacity_gib": 15.8,
            "required_free_ram_gib": 9.5,
            "required_free_vram_gib": 9.5,
            "reasons": [],
        }

        self.policy = {
            "admitted": True,
            "required_ram_gib": 11.87,
            "required_free_vram_gib": 9.93,
            "available_ram_gib": 15.0,
            "available_vram_gib": 13.0,
            "reasons": [],
        }

    def evaluate(self, **kwargs):
        with patch(
            "workbench.measured_profile_admission.build_profile_candidate",
            return_value=self.profile,
        ), patch(
            "workbench.measured_profile_admission.evaluate_calibration_admission",
            return_value=self.policy,
        ):
            return evaluate_measured_admission(
                {},
                [],
                self.model,
                self.snapshot,
                self.identity,
                **kwargs,
            )

    def assert_blocked(self, result):
        self.assertFalse(result["would_admit_diagnostic"])
        self.assertFalse(result["generation_authorized"])
        self.assertFalse(result["production_admitted"])
        self.assertEqual(result["status"], "blocked")

    def test_diagnostic_candidate(self):
        result = self.evaluate()

        self.assertTrue(result["would_admit_diagnostic"])
        self.assertFalse(result["generation_authorized"])
        self.assertFalse(result["production_admitted"])

    def test_conservative_calibration_floor(self):
        result = self.evaluate()

        self.assertEqual(result["required_free_ram_gib"], 11.87)
        self.assertEqual(result["required_free_vram_gib"], 9.93)

    def test_larger_measured_requirement_preserved(self):
        self.profile["required_free_ram_gib"] = 14.0

        result = self.evaluate()

        self.assertEqual(result["required_free_ram_gib"], 14.0)

    def test_insufficient_ram_blocked(self):
        self.profile["required_free_ram_gib"] = 16.0
        self.assert_blocked(self.evaluate())

    def test_insufficient_vram_blocked(self):
        self.profile["required_free_vram_gib"] = 14.0
        self.assert_blocked(self.evaluate())

    def test_long_context_blocked(self):
        self.assert_blocked(self.evaluate(context=8192))

    def test_large_generation_blocked(self):
        self.assert_blocked(self.evaluate(generation_limit=2048))

    def test_insufficient_evidence_blocked(self):
        self.profile["status"] = "insufficient_evidence"
        self.profile["reasons"] = ["Not enough observations."]

        self.assert_blocked(self.evaluate())

    def test_identity_change_blocked(self):
        self.identity["digest"] = "b" * 64
        self.assert_blocked(self.evaluate())

    def test_hardware_change_blocked(self):
        self.snapshot["gpu_capacity_gib"] = 20.0
        self.assert_blocked(self.evaluate())

    def test_calibration_policy_blocked(self):
        self.policy["admitted"] = False
        self.policy["reasons"] = ["Another model is loaded."]

        self.assert_blocked(self.evaluate())

    def test_production_profile_rejected(self):
        self.profile["production_admitted"] = True
        self.assert_blocked(self.evaluate())

    @patch(
        "workbench.measured_profile_admission.evaluate_admission"
    )
    def test_existing_profile_preserved(self, evaluate):
        evaluate.return_value = {"admitted": True}

        model = next(iter(MODEL_ESTIMATES))

        result = evaluate_measured_admission(
            {},
            [],
            model,
            self.snapshot,
            {},
        )

        self.assertEqual(result["source"], "predefined")
        self.assertTrue(result["existing_profile_admitted"])
        self.assertFalse(result["generation_authorized"])

        evaluate.assert_called_once_with(
            model,
            self.snapshot,
            num_ctx=4096,
        )


if __name__ == "__main__":
    unittest.main()
