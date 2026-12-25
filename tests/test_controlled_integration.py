"""Offline regression tests for controlled benchmark CLI and reports."""

import argparse
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))

import benchmark_runner as runner
from lib.results import build_result_record, build_summary_record
from lib.environment import collect_llama_cpp_environment_metadata


def fake_result(*, response="Final answer", thinking="", reason="eos", truncated=False):
    return {
        "response": response,
        "thinking": thinking,
        "done": True,
        "done_reason": reason,
        "total_duration": None,
        "load_duration": None,
        "eval_count": 10,
        "eval_duration": 200_000_000,
        "llama_cpp_metadata": {"truncated": truncated},
        "controlled_metadata": {
            "prompt_sha256": "a" * 64,
            "client_duration_ns": 500_000_000,
            "requested_parameters": {"temperature": 0, "seed": 42},
            "requested_context_size": 4096,
            "requested_max_tokens": 4096,
        },
    }


def record(result, *, think=True):
    return build_result_record(
        result=result,
        prompt_name="test.md",
        prompt_text="Test",
        model=runner.DEFAULT_LLAMA_CPP_MODEL,
        think_enabled=think,
        run_type="warm",
        run_number=1,
        total_runs=1,
        batch_timestamp="test",
        environment={"inference_engine": "llama.cpp"},
    )


class ControlledIntegrationTests(unittest.TestCase):
    def test_native_default_and_endpoints(self):
        for engine, native, controlled in (
            ("ollama", runner.DEFAULT_API_URL, runner.DEFAULT_OLLAMA_RAW_URL),
            ("llama.cpp", runner.DEFAULT_LLAMA_CPP_API_URL, runner.DEFAULT_LLAMA_CPP_RAW_URL),
        ):
            args = argparse.Namespace(engine=engine, model=runner.DEFAULT_MODEL, api_url=None)
            self.assertEqual(runner.resolve_engine_configuration(args)[1], native)
            args.mode = "controlled"
            self.assertEqual(runner.resolve_engine_configuration(args)[1], controlled)

    def test_cli_default(self):
        with patch.object(sys, "argv", ["benchmark_runner.py", "finnish"]):
            self.assertEqual(runner.parse_arguments().mode, "native")

    def test_controlled_paths(self):
        for engine, model in (
            ("ollama", runner.DEFAULT_MODEL),
            ("llama.cpp", runner.DEFAULT_LLAMA_CPP_MODEL),
        ):
            native = runner.get_engine_results_dir(engine=engine, model=model)
            controlled = runner.get_engine_results_dir(engine=engine, model=model, mode="controlled")
            self.assertNotEqual(native, controlled)
            self.assertEqual(controlled.parent.parent.name, "controlled")
            self.assertNotIn(".gguf", controlled.name.lower())

    def test_controlled_all_requires_named_prompt(self):
        args = argparse.Namespace(mode="controlled", run_all=True, repeat=1, prompt=None)
        with self.assertRaises(ValueError):
            runner.validate_arguments(args)

    def test_strict_llama_model_identity(self):
        def collect(ids):
            data = {"data": [{"id": name, "meta": {"n_ctx": 4096}} for name in ids]}
            with patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps(data).encode())):
                return collect_llama_cpp_environment_metadata(
                    api_url=runner.DEFAULT_LLAMA_CPP_RAW_URL,
                    model=runner.DEFAULT_LLAMA_CPP_MODEL,
                    timeout=5,
                    strict_selection=True,
                )
        identity = "F:/AI/" + runner.DEFAULT_LLAMA_CPP_MODEL
        self.assertEqual(collect([identity])["llama_cpp_model_id"], identity)
        with self.assertRaises(ValueError):
            collect(["other.gguf"])
        with self.assertRaises(ValueError):
            collect([identity, "other.gguf"])

    def test_native_record_unchanged_response(self):
        data = fake_result(response="Original")
        del data["controlled_metadata"]
        r = record(data)
        self.assertEqual(r["benchmark_mode"], "native")
        self.assertEqual(r["response"], "Original")
        self.assertNotIn("answer_complete", r)

    def test_completed_thinking(self):
        r = record(fake_result(response="<think>Reason</think>Answer"))
        self.assertEqual(r["response"], "Answer")
        self.assertEqual(r["thinking"], "Reason")
        self.assertEqual(r["raw_response"], "<think>Reason</think>Answer")
        self.assertTrue(r["answer_complete"])

    def test_limit_with_partial_answer(self):
        r = record(fake_result(response="Partial", reason="length"))
        self.assertFalse(r["answer_complete"])
        self.assertEqual(r["completion_status"], "generation_limit")

    def test_unclosed_thinking(self):
        r = record(fake_result(response="<think>Unfinished", reason="limit"))
        self.assertEqual(r["response"], "")
        self.assertEqual(r["thinking"], "Unfinished")
        self.assertFalse(r["answer_complete"])

    def test_empty_and_truncated(self):
        for data in (fake_result(response="", thinking="Only thinking"), fake_result(truncated=True)):
            self.assertFalse(record(data)["answer_complete"])

    def test_summary_retains_failures_and_client_time(self):
        records = [record(fake_result()), record(fake_result(reason="limit"))]
        summary = build_summary_record(records)
        self.assertEqual(summary["complete_answer_count"], 1)
        self.assertEqual(summary["incomplete_answer_count"], 1)
        self.assertEqual(summary["statistics"]["client_duration_seconds"]["mean"], 0.5)
        self.assertEqual(summary["runs"][1]["completion_status"], "generation_limit")

    def test_controlled_batch_writes_json_and_markdown(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            prompt = root / "test.md"
            prompt.write_text("Test", encoding="utf-8")
            with (
                patch.object(runner, "RESULTS_DIR", root / "results"),
                patch.object(runner, "ResourceSampler") as sampler,
                patch.object(runner, "call_controlled", side_effect=[
                    fake_result(),
                    fake_result(response="<think>Unfinished", reason="limit"),
                ]) as adapter,
                patch.object(runner, "call_llama_cpp") as native,
                contextlib.redirect_stdout(io.StringIO()),
            ):
                sampler.return_value.stop.return_value = None
                records, summary = runner.run_prompt_batch(
                    engine="llama.cpp", mode="controlled", prompt_path=prompt,
                    model=runner.DEFAULT_LLAMA_CPP_MODEL, think_enabled=True,
                    repeat=2, api_url=runner.DEFAULT_LLAMA_CPP_RAW_URL,
                    timeout=5, batch_timestamp="test",
                    environment={"inference_engine": "llama.cpp"},
                )
                native.assert_not_called()
                self.assertEqual(adapter.call_count, 2)
                self.assertEqual(adapter.call_args.kwargs["engine"], "llama.cpp")
                output = runner.get_engine_results_dir(
                    engine="llama.cpp", model=runner.DEFAULT_LLAMA_CPP_MODEL, mode="controlled"
                )
                self.assertEqual(len(list(output.glob("*.json"))), 3)
                self.assertEqual(len(list(output.glob("*.md"))), 3)
                saved = json.loads(next(output.glob("*summary.json")).read_text(encoding="utf-8"))
                self.assertEqual(saved["incomplete_answer_count"], 1)
                md = next(output.glob("*summary.md")).read_text(encoding="utf-8")
                self.assertIn("Incomplete answers: 1", md)
                self.assertNotIn("None s", md)


if __name__ == "__main__":
    unittest.main()
