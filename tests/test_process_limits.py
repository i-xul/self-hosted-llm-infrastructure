import subprocess
import sys
import unittest

from workbench.process_limits import (
    OutputLimitExceeded,
    run_bounded,
)


class ProcessLimitTests(unittest.TestCase):

    def test_normal_output(self):
        result = run_bounded(
            [sys.executable, "-c", "print('hello')"],
            timeout=10,
        )

        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "hello")

    def test_input_delivery(self):
        result = run_bounded(
            [
                sys.executable,
                "-c",
                "import sys; print(sys.stdin.read())",
            ],
            input_text="test input",
            timeout=10,
        )

        self.assertEqual(
            result.stdout.strip(),
            "test input",
        )

    def test_output_limit(self):
        with self.assertRaises(OutputLimitExceeded):
            run_bounded(
                [
                    sys.executable,
                    "-c",
                    "print('x' * 1000000)",
                ],
                max_output_bytes=1024,
                timeout=10,
            )

    def test_timeout(self):
        with self.assertRaises(subprocess.TimeoutExpired):
            run_bounded(
                [
                    sys.executable,
                    "-c",
                    "import time; time.sleep(10)",
                ],
                timeout=0.2,
            )


if __name__ == "__main__":
    unittest.main()
