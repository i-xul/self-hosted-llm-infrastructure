"""Bootstrap calibration integration tests."""

import hashlib
import json
import unittest

from unittest.mock import Mock, patch

from workbench.calibration_bootstrap import (
    generate_initial_calibration,
    request_local_generation,
)

from workbench.model_calibration import (
    run_calibration,
    snapshot_record,
)

from workbench.resource_admission import (
    ResourceSnapshot,
    MODEL_ESTIMATES,
)


class BootstrapCalibrationTests(unittest.TestCase):

    def setUp(self):
        self.model = "bootstrap-test:8b"

        self.fixture = {
            "name": self.model,
            "digest": "a" * 64,
            "size_bytes": 5 * 1024 ** 3,
            "format": "gguf",
            "architecture": "qwen3",
            "quantization": "Q4_K_M",
            "capabilities": ["completion", "thinking"],
            "context_length": 40960,
            "block_count": 36,
            "embedding_length": 4096,
            "attention_head_count": 32,
            "attention_head_count_kv": 8,
            "attention_key_length": 128,
            "attention_value_length": 128,
            "expert_count": None,
            "expert_used_count": None,
        }

        self.metadata = self.build_metadata(self.fixture)

        self.identity = {
            "model": self.model,
            "digest": self.fixture["digest"],
            "ollama_version": "test-version",
        }

        self.baseline = ResourceSnapshot(
            free_ram_gib=20.0,
            dedicated_gpu_used_gib=2.0,
            active_models=(),
        )

        self.active = ResourceSnapshot(
            free_ram_gib=14.0,
            dedicated_gpu_used_gib=9.0,
            active_models=(self.model,),
        )

        self.reader = Mock(return_value=self.baseline)

        self.response = {
            "model": self.model,
            "response": "RESOURCE_CALIBRATION_OK",
            "done": True,
            "done_reason": "stop",
            "eval_count": 4,
        }

    @staticmethod
    def build_metadata(fixture):
        models = [fixture]

        data = json.dumps(
            models,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")

        return {
            "models": models,
            "model_count": 1,
            "ollama_version": "test-version",
            "metadata_sha256": hashlib.sha256(data).hexdigest(),
        }

    def monitor(self, operation, reader, interval):
        try:
            response = operation()
            error = None
        except Exception as exception:
            response = None
            error = str(exception)

        return {
            "response": response,
            "error": error,
            "samples": [snapshot_record(self.active)],
            "sampling_errors": [],
        }

    def calibrate(self, **kwargs):
        return run_calibration(
            self.metadata,
            self.model,
            kwargs.pop("context", 4096),
            bootstrap=kwargs.pop("bootstrap", True),
            snapshot_reader=self.reader,
            identity_reader=lambda model: self.identity,
            monitor=self.monitor,
            **kwargs,
        )

    def test_explicit_bootstrap_required(self):
        with self.assertRaises(ValueError):
            self.calibrate(bootstrap=False)

    def test_existing_profile_path_preserved(self):
        model = next(iter(MODEL_ESTIMATES))

        with self.assertRaises(ValueError):
            run_calibration(
                self.metadata,
                model,
                4096,
                bootstrap=True,
            )

    def test_unsupported_context_blocked(self):
        with self.assertRaises(ValueError):
            self.calibrate(context=8192)

    def test_policy_override_blocked(self):
        with self.assertRaises(ValueError):
            self.calibrate(admission=Mock())

    def test_generator_override_blocked(self):
        with self.assertRaises(ValueError):
            self.calibrate(generator=Mock())

    @patch(
        "workbench.model_calibration.generate_initial_calibration"
    )
    def test_blocked_admission_never_generates(self, generate):
        self.reader.return_value = ResourceSnapshot(
            free_ram_gib=5.0,
            dedicated_gpu_used_gib=2.0,
            active_models=(),
        )

        result = self.calibrate()

        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["generation_attempts"], 0)

        generate.assert_not_called()

    @patch(
        "workbench.model_calibration.generate_initial_calibration"
    )
    def test_successful_bootstrap_integration(self, generate):
        generate.return_value = self.response

        result = self.calibrate()

        self.assertEqual(
            result["status"],
            "measurement_completed",
        )
        self.assertEqual(result["calibration_mode"], "bootstrap")

        self.assertTrue(result["model_unloaded"])
        self.assertTrue(result["response_correct"])

        self.assertEqual(
            result["measurements"]["active_model_samples"],
            1,
        )

        self.assertFalse(result["eligible_for_profile_update"])

        generate.assert_called_once()

    @patch("workbench.calibration_bootstrap.time.sleep")
    @patch(
        "workbench.calibration_bootstrap.request_local_generation"
    )
    @patch("workbench.calibration_bootstrap.collect_metadata")
    def test_bounded_request_payload(self, collect, request, sleep):
        collect.return_value = self.metadata
        request.return_value = self.response

        result = generate_initial_calibration(
            self.metadata,
            self.model,
            snapshot_reader=self.reader,
        )

        self.assertEqual(result, self.response)

        collect.assert_called_once_with(models=[self.model])

        payload = request.call_args.args[0]

        self.assertEqual(payload["model"], self.model)
        self.assertEqual(payload["options"]["num_ctx"], 4096)
        self.assertEqual(payload["options"]["num_predict"], 64)
        self.assertEqual(payload["options"]["temperature"], 0)
        self.assertEqual(payload["options"]["seed"], 42)
        self.assertEqual(payload["keep_alive"], "20s")
        self.assertFalse(payload["think"])
        self.assertFalse(payload["stream"])

        sleep.assert_called_once_with(25)

    @patch(
        "workbench.calibration_bootstrap.request_local_generation"
    )
    @patch("workbench.calibration_bootstrap.collect_metadata")
    def test_metadata_change_blocks_generation(self, collect, request):
        changed = dict(self.fixture)
        changed["digest"] = "b" * 64
        collect.return_value = self.build_metadata(changed)

        with self.assertRaises(RuntimeError):
            generate_initial_calibration(
                self.metadata,
                self.model,
                snapshot_reader=self.reader,
            )

        request.assert_not_called()

    @patch(
        "workbench.calibration_bootstrap.request_local_generation"
    )
    @patch("workbench.calibration_bootstrap.collect_metadata")
    def test_resource_change_blocks_generation(self, collect, request):
        collect.return_value = self.metadata

        self.reader.return_value = ResourceSnapshot(
            free_ram_gib=5.0,
            dedicated_gpu_used_gib=2.0,
            active_models=(),
        )

        with self.assertRaises(RuntimeError):
            generate_initial_calibration(
                self.metadata,
                self.model,
                snapshot_reader=self.reader,
            )

        request.assert_not_called()

    @patch("workbench.calibration_bootstrap.time.sleep")
    @patch(
        "workbench.calibration_bootstrap.request_local_generation"
    )
    @patch("workbench.calibration_bootstrap.collect_metadata")
    def test_failed_request_waits_for_retention(self, collect, request, sleep):
        collect.return_value = self.metadata
        request.side_effect = RuntimeError("Simulated API error")

        with self.assertRaises(RuntimeError):
            generate_initial_calibration(
                self.metadata,
                self.model,
                snapshot_reader=self.reader,
            )

        sleep.assert_called_once_with(25)

    @patch(
        "workbench.calibration_bootstrap.http.client.HTTPConnection"
    )
    def test_local_endpoint_only(self, connection):
        client = connection.return_value
        response = client.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps(
            self.response
        ).encode("utf-8")

        result = request_local_generation({
            "model": self.model,
        })

        self.assertEqual(result, self.response)

        connection.assert_called_once_with(
            "127.0.0.1",
            11434,
            timeout=600,
        )

        self.assertEqual(
            client.request.call_args.args[:2],
            ("POST", "/api/generate"),
        )

        client.close.assert_called_once()

    @patch(
        "workbench.calibration_bootstrap.http.client.HTTPConnection"
    )
    def test_http_redirect_not_followed(self, connection):
        client = connection.return_value
        client.getresponse.return_value.status = 302

        with self.assertRaises(RuntimeError):
            request_local_generation({"model": self.model})

        client.request.assert_called_once()
        client.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
