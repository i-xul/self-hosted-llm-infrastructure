"""Bounded subprocess execution."""

from __future__ import annotations

import subprocess
import threading
import time


class OutputLimitExceeded(RuntimeError):
    """The subprocess exceeded its permitted output size."""


def run_bounded(
    command,
    *,
    input_text="",
    timeout=45,
    max_output_bytes=65536,
):
    """Capture combined process output using bounded memory."""

    if timeout <= 0 or max_output_bytes <= 0:
        raise ValueError("Invalid process limits.")

    process = subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        bufsize=0,
    )

    output = bytearray()

    exceeded = threading.Event()
    reader_done = threading.Event()
    writer_done = threading.Event()

    reader_errors = []
    writer_errors = []

    def read_output():
        try:
            while True:
                chunk = process.stdout.read(8192)

                if not chunk:
                    break

                remaining = max_output_bytes - len(output)

                if len(chunk) > remaining:
                    output.extend(chunk[:remaining])
                    exceeded.set()
                    break

                output.extend(chunk)

        except OSError as error:
            reader_errors.append(error)

        finally:
            reader_done.set()

    def write_input():
        try:
            with process.stdin:
                data = memoryview(input_text.encode("utf-8"))

                while data:
                    written = process.stdin.write(data)

                    if not written:
                        raise OSError("Incomplete subprocess input.")

                    data = data[written:]

        except BrokenPipeError:
            pass

        except OSError as error:
            writer_errors.append(error)

        finally:
            writer_done.set()

    reader = threading.Thread(
        target=read_output,
        daemon=True,
    )

    writer = threading.Thread(
        target=write_input,
        daemon=True,
    )

    reader.start()
    writer.start()

    deadline = time.monotonic() + timeout

    try:
        while True:
            if exceeded.is_set():
                raise OutputLimitExceeded(
                    f"Output exceeded {max_output_bytes} bytes."
                )

            if reader_errors or writer_errors:
                raise RuntimeError("Subprocess pipe failed.")

            if (
                process.poll() is not None
                and reader_done.is_set()
                and writer_done.is_set()
            ):
                if exceeded.is_set():
                    raise OutputLimitExceeded(
                        "Subprocess output limit exceeded."
                    )

                if reader_errors or writer_errors:
                    raise RuntimeError("Subprocess pipe failed.")

                break

            if time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired(
                    command,
                    timeout,
                )

            time.sleep(0.01)

        return subprocess.CompletedProcess(
            args=command,
            returncode=process.returncode,
            stdout=bytes(output).decode(
                "utf-8",
                errors="replace",
            ),
            stderr="",
        )

    finally:
        if process.poll() is None:
            process.kill()

        process.wait(timeout=5)

        reader.join(timeout=2)
        writer.join(timeout=2)

        if reader_done.is_set():
            process.stdout.close()
