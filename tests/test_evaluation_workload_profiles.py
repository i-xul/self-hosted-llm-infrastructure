"""Workload resource registry integrity and admission tests."""

import copy
import json
import tempfile
import unittest

from dataclasses import asdict
from pathlib import Path

from workbench.evaluation_workload_profiles import (
    build_profile,
    build_registry,
    read_registry,
    evaluate_profile,
    digest_json,
)
from workbench.model_calibration import summarize_measurements
from workbench.resource_admission import ResourceSnapshot


IDENTITY = {
    "model": "test-model:8b",
    "digest": "a" * 64,
    "ollama_version": "test-version",
}


def snapshot(**changes):
    values = {
        "free_ram_gib": 20.0,
        "dedicated_gpu_used_gib": 1.0,
        "gpu_capacity_gib": 16.0,
    }

    values.update(changes)

    return ResourceSnapshot(**values)


def evidence():
    baseline = asdict(snapshot())

    active = asdict(snapshot(
        free_ram_gib=15.0,
        dedicated_gpu_used_gib=7.0,
        active_models=(IDENTITY["model"],),
    ))

    samples = [
        baseline,
        active,
        copy.deepcopy(active),
        copy.deepcopy(baseline),
    ]

    return {
        "version": "1.1.0",
        "model": IDENTITY["model"],
        "model_identity": dict(IDENTITY),
        "status": "measurement_completed",
        "eligible_for_profile_review": True,
        "production_authorized": False,
        "generation_attempts": 1,
        "cloud_api_requests": 0,
        "context": 8192,
        "generation_limit": 2048,
        "reasons": [],
        "baseline": baseline,
        "samples": samples,
        "measurements": summarize_measurements(
            samples, IDENTITY["model"]
        ),
        "response": {
            "model": IDENTITY["model"],
            "done": True,
            "done_reason": "length",
            "prompt_eval_count": 4200,
            "eval_count": 2048,
        },
        "admission": {
            "candidate_for_calibration": True,
            "model_identity": dict(IDENTITY),
            "context": 8192,
            "generation_limit": 2048,
            "required_ram_gib": 12.0,
            "required_vram_gib": 10.0,
        },
    }


class WorkloadProfileTests(unittest.TestCase):

    def test_valid_profile(self):
        profile = build_profile(evidence(), IDENTITY)
        self.assertEqual(profile["required_free_ram_gib"], 12.0)
        self.assertEqual(profile["required_free_vram_gib"], 10.0)
        self.assertFalse(profile["production_authorized"])

    def test_rejected_evidence(self):
        report = evidence()
        report["status"] = "measurement_rejected"

        with self.assertRaises(ValueError):
            build_profile(report, IDENTITY)

    def test_identity_change(self):
        identity = dict(IDENTITY, digest="b" * 64)

        with self.assertRaises(ValueError):
            build_profile(evidence(), identity)

    def test_modified_samples_rejected(self):
        report = evidence()
        report["samples"][1]["free_ram_gib"] = 4.0

        with self.assertRaises(ValueError):
            build_profile(report, IDENTITY)

    def test_duplicate_profile_rejected(self):
        with self.assertRaises(ValueError):
            build_registry([
                (evidence(), IDENTITY),
                (evidence(), IDENTITY),
            ])

    def test_registry_roundtrip(self):
        registry = build_registry([(evidence(), IDENTITY)])

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "registry.json"

            path.write_text(
                json.dumps(registry), encoding="utf-8"
            )

            loaded = read_registry(path)
            self.assertEqual(loaded["record_count"], 1)

    def test_modified_profile_rejected(self):
        registry = build_registry([(evidence(), IDENTITY)])

        registry["records"][0]["profile"][
            "required_free_ram_gib"
        ] = 0.1

        registry["records_sha256"] = digest_json(
            registry["records"]
        )

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "registry.json"

            path.write_text(
                json.dumps(registry), encoding="utf-8"
            )

            with self.assertRaises(ValueError):
                read_registry(path)

    def test_readiness_does_not_authorize_generation(self):
        result = evaluate_profile(
            build_profile(evidence(), IDENTITY),
            IDENTITY,
            snapshot(),
            8192,
            2048,
        )

        self.assertTrue(result["resource_ready"])
        self.assertFalse(result["generation_authorized"])

    def test_low_memory_blocks(self):
        result = evaluate_profile(
            build_profile(evidence(), IDENTITY),
            IDENTITY,
            snapshot(free_ram_gib=4),
            8192,
            2048,
        )

        self.assertFalse(result["resource_ready"])

    def test_larger_workload_blocks(self):
        result = evaluate_profile(
            build_profile(evidence(), IDENTITY),
            IDENTITY,
            snapshot(),
            12288,
            4096,
        )

        self.assertFalse(result["resource_ready"])


if __name__ == "__main__":
    unittest.main()
