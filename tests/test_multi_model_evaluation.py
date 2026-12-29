"""Regression tests for multi-model evaluation support."""

import json
import tempfile
import unittest

from pathlib import Path
from unittest.mock import Mock, patch

from workbench.evaluation_catalog import build_plan
from workbench.evaluation_checkpoint import read_job_results
from workbench.evaluation_engine import (
    NUM_CTX,
    NUM_PREDICT,
    run_prompt_jobs,
    supports_benchmark_model,
)
from workbench.evaluation_resources import check_evaluation_resources
from workbench.resource_admission import (
    MODEL_ESTIMATES,
    ResourceAdmissionError,
)


ROOT = Path(__file__).resolve().parents[1]

CATALOG = json.loads(
    (ROOT / "workbench/evaluation_catalog.json")
    .read_text(encoding="utf-8")
)

EXPECTED_MODELS = {
    "qwen3.6:27b-q4_K_M",
    "devstral-small-2:24b",
    "qwen3-coder:30b-a3b-q4_K_M",
    "qwen2.5-coder:32b-instruct-q4_K_M",
}


class MultiModelEvaluationTests(unittest.TestCase):

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

    def plan(self, model):
        return build_plan(ROOT, CATALOG, model, "quick")

    def identity(self, model):
        return {
            "model": model,
            "digest": "a" * 64,
            "ollama_version": "test-version",
        }

    def generator(self):
        return Mock(return_value={
            "response": "Simulated answer.",
            "done": True,
            "done_reason": "stop",
            "eval_count": 4,
        })

    def test_supported_model_set(self):
        self.assertEqual(set(MODEL_ESTIMATES), EXPECTED_MODELS)

        for model in EXPECTED_MODELS:
            with self.subTest(model=model):
                self.assertTrue(supports_benchmark_model(model))

    def test_all_supported_models_execute(self):
        for index, model in enumerate(sorted(EXPECTED_MODELS)):
            with self.subTest(model=model):
                checkpoint = self.directory / f"model-{index}.sqlite3"
                generate = self.generator()

                result = run_prompt_jobs(
                    ROOT,
                    CATALOG,
                    self.plan(model),
                    checkpoint,
                    identity=self.identity,
                    generate=generate,
                )

                self.assertEqual(result["progress"]["completed"], 1)
                self.assertEqual(result["progress"]["pending"], 3)
                self.assertIsNone(result["error"])

                generate.assert_called_once()

                args, kwargs = generate.call_args

                self.assertEqual(args[0], model)
                self.assertEqual(kwargs["num_ctx"], NUM_CTX)
                self.assertEqual(kwargs["num_predict"], NUM_PREDICT)

                record = read_job_results(checkpoint)[0]

                self.assertEqual(record["result"]["model"], model)
                self.assertTrue(record["result"]["answer_complete"])

    def test_unprofiled_models_blocked(self):
        models = (
            "qwen3:8b",
            "llama3.1:8b",
            "gemma3:12b",
            "phi4:14b",
            "qwen2.5-coder:14b",
        )

        for model in models:
            with self.subTest(model=model):
                checkpoint = self.directory / "blocked.sqlite3"
                generate = self.generator()

                self.assertFalse(supports_benchmark_model(model))

                with self.assertRaises(ValueError):
                    run_prompt_jobs(
                        ROOT,
                        CATALOG,
                        self.plan(model),
                        checkpoint,
                        identity=self.identity,
                        generate=generate,
                    )

                generate.assert_not_called()
                self.assertFalse(checkpoint.exists())

    def test_fallback_models_preserve_pending_on_resource_block(self):
        for index, model in enumerate(sorted(EXPECTED_MODELS)):
            with self.subTest(model=model):
                checkpoint = self.directory / f"blocked-{index}.sqlite3"

                generate = Mock(
                    side_effect=ResourceAdmissionError(
                        "Insufficient resources."
                    )
                )

                result = run_prompt_jobs(
                    ROOT,
                    CATALOG,
                    self.plan(model),
                    checkpoint,
                    identity=self.identity,
                    generate=generate,
                )

                self.assertEqual(result["stop_reason"], "resource_blocked")
                self.assertEqual(result["progress"]["pending"], 4)
                self.assertEqual(result["progress"]["running"], 0)

    def test_checkpoint_rejects_different_model(self):
        checkpoint = self.directory / "shared.sqlite3"
        generate = self.generator()

        models = sorted(EXPECTED_MODELS)

        run_prompt_jobs(
            ROOT,
            CATALOG,
            self.plan(models[0]),
            checkpoint,
            identity=self.identity,
            generate=generate,
        )

        with self.assertRaises(RuntimeError):
            run_prompt_jobs(
                ROOT,
                CATALOG,
                self.plan(models[1]),
                checkpoint,
                identity=self.identity,
                generate=generate,
            )

        self.assertEqual(generate.call_count, 1)

    def test_resource_readiness_matches_engine_support(self):
        module = "workbench.evaluation_resources"

        for model in EXPECTED_MODELS:
            for admitted in (True, False):
                with self.subTest(model=model, admitted=admitted):
                    decision = {
                        "existing_profile_admitted": admitted,
                    }

                    with (
                        patch(
                            module + ".verify_local_metadata",
                            return_value=self.identity(model),
                        ),
                        patch(
                            module + ".read_registry",
                            return_value=[],
                        ),
                        patch(module + ".read_snapshot"),
                        patch(
                            module + ".evaluate_measured_admission",
                            return_value=decision,
                        ),
                        patch(module + ".run_calibration") as calibrate,
                    ):
                        report = check_evaluation_resources(
                            {},
                            self.directory / "registry.sqlite3",
                            model,
                        )

                        self.assertTrue(
                            report["benchmark_engine_supported"]
                        )

                        self.assertEqual(
                            report["benchmark_ready"], admitted
                        )

                        self.assertFalse(
                            report["generation_authorized"]
                        )

                        calibrate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
