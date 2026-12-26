import hashlib
import subprocess
import unittest

from unittest.mock import patch

from workbench.process_limits import OutputLimitExceeded

from workbench.docker_runner import (
    DEFAULT_IMAGE_ID,
    DockerRunner,
    parse_acceptance_result,
)


TEST_NAMES = ("test_first", "test_second")

PASS_OUTPUT = (
    "test_first (sample.Tests.test_first) ... ok\n"
    "test_second (sample.Tests.test_second) ... ok\n"
)

FAIL_OUTPUT = (
    "test_first (sample.Tests.test_first) ... ok\n"
    "test_second (sample.Tests.test_second) ... FAIL\n"
)


class DockerRunnerTests(unittest.TestCase):

    def test_pinned_image_required(self):
        with self.assertRaises(ValueError):
            DockerRunner(image_id="python:latest")

    def test_timeout_limit(self):
        with self.assertRaises(ValueError):
            DockerRunner(timeout=0)

    def test_security_flags(self):
        command = DockerRunner().build_command("test-container")

        self.assertIn("--rm", command)
        self.assertIn("--read-only", command)

        expected = {
            "--network": "none",
            "--pull": "never",
            "--log-driver": "none",
            "--cap-drop": "ALL",
            "--security-opt": "no-new-privileges:true",
            "--user": "65532:65532",
            "--memory": "256m",
            "--memory-swap": "256m",
            "--cpus": "1.0",
            "--pids-limit": "32",
        }

        for flag, value in expected.items():
            self.assertEqual(
                command[command.index(flag) + 1],
                value,
            )

        self.assertNotIn("--privileged", command)
        self.assertNotIn("--mount", command)
        self.assertNotIn("--volume", command)
        self.assertNotIn("-v", command)
        self.assertIn(DEFAULT_IMAGE_ID, command)

    @patch("workbench.docker_runner.subprocess.run")
    def test_unreviewed_candidate_rejected(self, run):
        with self.assertRaises(ValueError):
            DockerRunner().run_reviewed(
                candidate=b"print(123)",
                acceptance_tests=b"# tests",
                reviewed_sha256="0" * 64,
                expected_tests=TEST_NAMES,
            )

        run.assert_not_called()

    def test_successful_acceptance(self):
        result = parse_acceptance_result(
            output=PASS_OUTPUT,
            exit_code=0,
            expected_tests=TEST_NAMES,
            candidate_sha256="a" * 64,
        )

        self.assertTrue(result["accepted"])
        self.assertEqual(result["passed"], 2)

    def test_failed_acceptance(self):
        result = parse_acceptance_result(
            output=FAIL_OUTPUT,
            exit_code=1,
            expected_tests=TEST_NAMES,
            candidate_sha256="a" * 64,
        )

        self.assertFalse(result["accepted"])
        self.assertEqual(result["failed"], 1)

    def test_missing_tests_rejected(self):
        with self.assertRaises(RuntimeError):
            parse_acceptance_result(
                output="test_first (sample.Tests.test_first) ... ok\n",
                exit_code=0,
                expected_tests=TEST_NAMES,
                candidate_sha256="a" * 64,
            )

    def test_inconsistent_exit_code_rejected(self):
        with self.assertRaises(RuntimeError):
            parse_acceptance_result(
                output=FAIL_OUTPUT,
                exit_code=0,
                expected_tests=TEST_NAMES,
                candidate_sha256="a" * 64,
            )

    @patch.object(DockerRunner, "_execute")
    @patch.object(DockerRunner, "verify_image")
    def test_reviewed_candidate_accepted(self, verify, execute):
        candidate = b"def example(): return True\n"

        execute.return_value = subprocess.CompletedProcess(
            args=["docker"],
            returncode=0,
            stdout="",
            stderr=PASS_OUTPUT,
        )

        result = DockerRunner().run_reviewed(
            candidate=candidate,
            acceptance_tests=b"# trusted tests",
            reviewed_sha256=hashlib.sha256(candidate).hexdigest(),
            expected_tests=TEST_NAMES,
        )

        self.assertTrue(result["accepted"])
        verify.assert_called_once()
        execute.assert_called_once()

    @patch("workbench.docker_runner.subprocess.run")
    @patch("workbench.docker_runner.run_bounded")
    def test_timeout_triggers_cleanup(self, bounded, run):
        bounded.side_effect = subprocess.TimeoutExpired(
            cmd=["docker", "run"],
            timeout=45,
        )

        run.return_value = subprocess.CompletedProcess(
            args=["docker", "rm"],
            returncode=0,
            stdout="removed",
            stderr="",
        )

        with self.assertRaisesRegex(RuntimeError, "timed out"):
            DockerRunner()._execute("candidate", "tests")

        cleanup = run.call_args.args[0]

        self.assertEqual(
            cleanup[:3],
            ["docker", "rm", "--force"],
        )

    @patch("workbench.docker_runner.subprocess.run")
    @patch("workbench.docker_runner.run_bounded")
    def test_output_limit_triggers_cleanup(self, bounded, run):
        bounded.side_effect = OutputLimitExceeded(
            "Output limit exceeded."
        )

        run.return_value = subprocess.CompletedProcess(
            args=["docker", "rm"],
            returncode=0,
            stdout="removed",
            stderr="",
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "output limit exceeded",
        ):
            DockerRunner()._execute("candidate", "tests")

        cleanup = run.call_args.args[0]

        self.assertEqual(
            cleanup[:3],
            ["docker", "rm", "--force"],
        )


if __name__ == "__main__":
    unittest.main()
