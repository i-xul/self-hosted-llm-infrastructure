import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from workbench.routed_resume import (
    cached_generator,
    resume_routed_repair,
)


class RoutedResumeTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.root = Path(self.temp.name)
        directory = self.root / "attempt-1"
        directory.mkdir()

        self.response = {"done": False}
        self.evaluation = {
            "status": "invalid_candidate",
        }

        self.summary = {
            "stop_reason": "models_exhausted",
            "attempts": [{
                "attempt": 1,
                "model": "phi4",
                "evaluation": self.evaluation,
            }],
        }

        (self.root / "summary.json").write_text(
            json.dumps(self.summary), encoding="utf-8"
        )

        (directory / "prompt.txt").write_bytes(b"Repair task")

        (directory / "response.json").write_text(
            json.dumps(self.response), encoding="utf-8"
        )

        (directory / "result.json").write_text(
            json.dumps(self.evaluation), encoding="utf-8"
        )

    def test_reuse_cached_response(self):
        generate = Mock()

        replay = cached_generator(self.root, generate)

        self.assertEqual(
            replay("phi4", "Repair task"),
            self.response,
        )

        generate.assert_not_called()

    def test_new_generation_after_cache(self):
        generate = Mock(return_value={"done": True})

        replay = cached_generator(self.root, generate)

        replay("phi4", "Repair task")
        result = replay("coder", "Repair task")

        self.assertEqual(result, {"done": True})
        generate.assert_called_once_with("coder", "Repair task")

    def test_model_mismatch_rejected(self):
        generate = Mock()

        replay = cached_generator(self.root, generate)

        with self.assertRaises(RuntimeError):
            replay("coder", "Repair task")

        generate.assert_not_called()

    def test_prompt_mismatch_rejected(self):
        generate = Mock()

        replay = cached_generator(self.root, generate)

        with self.assertRaises(RuntimeError):
            replay("phi4", "Changed prompt")

        generate.assert_not_called()

    def test_nonpaused_resume_rejected(self):
        with self.assertRaises(ValueError):
            resume_routed_repair(
                previous_dir=self.root,
                approved_manifests=[],
            )
