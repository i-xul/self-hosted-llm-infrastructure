import shutil
import subprocess
import sys
import tempfile
import unittest

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TASK = ROOT / "workbench/tasks/service-health-report"


def run_fixture(implementation):
    if implementation not in {"starter", "reference"}:
        raise ValueError("Only trusted fixtures may be executed.")

    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory)

        for filename in ("policy.py", "health_report.py"):
            shutil.copyfile(
                TASK / implementation / filename,
                workspace / filename,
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


class MultiFileWorkbenchFixtureTests(unittest.TestCase):

    def test_reference_passes_all_tests(self):
        result = run_fixture("reference")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Ran 12 tests", result.stderr)

    def test_defective_starter_is_rejected(self):
        result = run_fixture("starter")

        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Ran 12 tests", result.stderr)
        self.assertIn("FAILED", result.stderr)
        self.assertIn(" ... ok", result.stderr)


if __name__ == "__main__":
    unittest.main()
