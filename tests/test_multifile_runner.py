import hashlib
import subprocess
import unittest

from unittest.mock import patch

from workbench.docker_runner import (
    DockerRunner,
    MAX_SOURCE_BYTES,
)

from workbench.multifile_runner import (
    MULTIFILE_EXECUTION_SCRIPT,
    MultiFileDockerRunner,
    manifest_sha256,
    validate_sources,
)


SOURCES = {
    "policy.py": b"def parse_policy(text): return []\n",
    "health_report.py": b"import policy\n",
}

HASHES = {
    name: hashlib.sha256(source).hexdigest()
    for name, source in SOURCES.items()
}

REQUIRED = ("policy.py", "health_report.py")

PASS_OUTPUT = "test_example (sample.Tests.test_example) ... ok\n"


class MultiFileRunnerTests(unittest.TestCase):

    def test_valid_reviewed_sources(self):
        decoded, hashes = validate_sources(
            SOURCES,
            HASHES,
            REQUIRED,
        )

        self.assertEqual(hashes, HASHES)
        self.assertEqual(decoded["policy.py"], SOURCES["policy.py"].decode())

    def test_manifest_order_independent(self):
        reversed_hashes = dict(reversed(list(HASHES.items())))

        self.assertEqual(
            manifest_sha256(HASHES),
            manifest_sha256(reversed_hashes),
        )

    def test_manifest_changes_with_file_hash(self):
        altered = dict(HASHES)
        altered["policy.py"] = "0" * 64

        self.assertNotEqual(
            manifest_sha256(HASHES),
            manifest_sha256(altered),
        )

    def test_missing_module_rejected(self):
        with self.assertRaises(ValueError):
            validate_sources(
                {"policy.py": SOURCES["policy.py"]},
                HASHES,
                REQUIRED,
            )

    def test_extra_module_rejected(self):
        sources = {**SOURCES, "extra.py": b"pass"}

        with self.assertRaises(ValueError):
            validate_sources(sources, HASHES, REQUIRED)

    def test_unsafe_filenames_rejected(self):
        for name in (
            "../escape.py",
            "C:/escape.py",
            "/tmp/escape.py",
            "folder/module.py",
            "folder\\module.py",
            "test_acceptance.py",
            "json.py",
            "unittest.py",
            "os.py",
        ):
            with self.subTest(name=name):
                source = b"pass\n"
                digest = hashlib.sha256(source).hexdigest()

                with self.assertRaises(ValueError):
                    validate_sources(
                        {name: source},
                        {name: digest},
                        (name,),
                    )

    def test_hash_mismatch_rejected(self):
        altered = dict(SOURCES)
        altered["policy.py"] += b"\n# modified"

        with self.assertRaises(ValueError):
            validate_sources(altered, HASHES, REQUIRED)

    def test_empty_source_rejected(self):
        with self.assertRaises(ValueError):
            validate_sources(
                {"policy.py": b""},
                {"policy.py": hashlib.sha256(b"").hexdigest()},
                ("policy.py",),
            )

    def test_combined_size_limit(self):
        source = b"x" * (MAX_SOURCE_BYTES // 2 + 1)

        sources = {
            "policy.py": source,
            "health_report.py": source,
        }

        hashes = {
            name: hashlib.sha256(value).hexdigest()
            for name, value in sources.items()
        }

        with self.assertRaises(ValueError):
            validate_sources(sources, hashes, REQUIRED)

    def test_base_security_configuration_preserved(self):
        original = DockerRunner().build_command("test-container")
        multiple = MultiFileDockerRunner().build_command("test-container")

        self.assertEqual(original[:-1], multiple[:-1])
        self.assertEqual(multiple[-1], MULTIFILE_EXECUTION_SCRIPT)

    @patch.object(MultiFileDockerRunner, "_execute")
    @patch.object(MultiFileDockerRunner, "verify_image")
    def test_multi_file_acceptance(self, verify, execute):
        execute.return_value = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout="",
            stderr=PASS_OUTPUT,
        )

        result = MultiFileDockerRunner().run_reviewed_files(
            sources=SOURCES,
            acceptance_tests=b"# acceptance tests\n",
            reviewed_sha256=HASHES,
            required_files=REQUIRED,
            expected_tests=("test_example",),
        )

        verify.assert_called_once()
        execute.assert_called_once()

        self.assertTrue(result["accepted"])
        self.assertEqual(result["source_file_count"], 2)
        self.assertEqual(result["source_sha256"], HASHES)
        self.assertEqual(
            result["candidate_sha256"],
            manifest_sha256(HASHES),
        )

        payload, test_source = execute.call_args.args

        self.assertIsInstance(payload, dict)
        self.assertEqual(set(payload), set(REQUIRED))
        self.assertEqual(test_source, "# acceptance tests\n")

    @patch.object(MultiFileDockerRunner, "_execute")
    @patch.object(MultiFileDockerRunner, "verify_image")
    def test_unreviewed_source_never_executed(self, verify, execute):
        with self.assertRaises(ValueError):
            MultiFileDockerRunner().run_reviewed_files(
                sources=SOURCES,
                acceptance_tests=b"# tests",
                reviewed_sha256={},
                required_files=REQUIRED,
                expected_tests=("test_example",),
            )

        verify.assert_not_called()
        execute.assert_not_called()

    def test_single_file_api_rejected(self):
        with self.assertRaises(TypeError):
            MultiFileDockerRunner().run_reviewed()


if __name__ == "__main__":
    unittest.main()
