"""Regression tests for bounded calibration retention."""

import unittest

from unittest.mock import patch

from workbench.model_calibration import (
    generate_retained_calibration,
)

from workbench.resource_admission import (
    generate_guarded_profile_local,
)


class CalibrationRetentionTests(unittest.TestCase):

    @patch("workbench.model_calibration.time.sleep")
    @patch(
        "workbench.model_calibration.generate_guarded_profile_local"
    )
    def test_retained_calibration(self, generate, sleep):
        generate.return_value = {"done": True}

        result = generate_retained_calibration(
            "test-model",
            "test-prompt",
            num_ctx=4096,
            num_predict=64,
        )

        generate.assert_called_once_with(
            "test-model",
            "test-prompt",
            num_ctx=4096,
            num_predict=64,
            keep_alive="20s",
        )

        sleep.assert_called_once_with(25)

        self.assertEqual(result, {"done": True})

    @patch("workbench.resource_admission.generate_profile_local")
    @patch("workbench.resource_admission.evaluate_admission")
    @patch("workbench.resource_admission.read_snapshot")
    def test_guard_forwards_explicit_retention(
        self,
        snapshot,
        evaluate,
        generate,
    ):
        evaluate.return_value = {"admitted": True}

        generate_guarded_profile_local(
            "test-model",
            "test-prompt",
            num_ctx=4096,
            num_predict=64,
            keep_alive="20s",
        )

        generate.assert_called_once_with(
            "test-model",
            "test-prompt",
            num_ctx=4096,
            num_predict=64,
            keep_alive="20s",
        )

    @patch("workbench.resource_admission.generate_profile_local")
    @patch("workbench.resource_admission.evaluate_admission")
    @patch("workbench.resource_admission.read_snapshot")
    def test_default_generation_behavior_unchanged(
        self,
        snapshot,
        evaluate,
        generate,
    ):
        evaluate.return_value = {"admitted": True}

        generate_guarded_profile_local(
            "test-model",
            "test-prompt",
        )

        generate.assert_called_once_with(
            "test-model",
            "test-prompt",
            num_ctx=4096,
            num_predict=2048,
        )


if __name__ == "__main__":
    unittest.main()
