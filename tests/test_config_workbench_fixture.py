import shutil
import subprocess
import sys
import tempfile
import unittest

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

TASK = (
    ROOT / "workbench" / "tasks"
    / "service-config-validation"
)


class ConfigWorkbenchFixtureTests(unittest.TestCase):

    def run_acceptance(self, implementation):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)

            shutil.copyfile(
                TASK / implementation,
                workspace / "candidate.py",
            )

            shutil.copyfile(
                TASK / "test_acceptance.py",
                workspace / "test_acceptance.py",
            )

            return subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    "-m",
                    "unittest",
                    "discover",
                    "-s",
                    str(workspace),
                    "-p",
                    "test_acceptance.py",
                    "-v",
                ],
                cwd=workspace,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )

    def test_reference_passes_all_acceptance_tests(self):
        result = self.run_acceptance("reference.py")

        self.assertEqual(
            result.returncode, 0, result.stderr
        )

        self.assertIn("Ran 15 tests", result.stderr)

    def test_defective_starter_is_rejected(self):
        result = self.run_acceptance("starter.py")

        self.assertEqual(
            result.returncode, 1, result.stderr
        )

        self.assertIn("Ran 15 tests", result.stderr)
        self.assertIn("FAIL:", result.stderr)


if __name__ == "__main__":
    unittest.main()
