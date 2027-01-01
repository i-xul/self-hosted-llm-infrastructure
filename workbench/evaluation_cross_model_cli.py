#!/usr/bin/env python3
"""Command-line interface for cross-model benchmark comparison.

This module provides a CLI to compare two evaluation profile reports
and output the results in JSON and/or Markdown formats.
"""

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from workbench.evaluation_cross_model import compare_model_reports

def _read_json_file(file_path: Path) -> dict[str, Any]:
    """Read and parse a JSON file.

    Args:
        file_path: Path to the JSON file to read.

    Returns:
        The parsed JSON content as a dictionary.

    Raises:
        ValueError: If the file cannot be read or parsed.
    """
    try:
        with file_path.open(encoding="utf-8") as f:
            content = json.load(f)
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON in {file_path}: {e}")
    except UnicodeDecodeError:
        raise ValueError(f"{file_path} is not valid UTF-8")
    except Exception as e:
        raise ValueError(f"Cannot read {file_path}: {e}")

    # Check for non-standard JSON constants
    def check_no_nan_or_inf(obj: Any) -> None:
        if isinstance(obj, float):
            if obj != obj:  # NaN check
                raise ValueError("JSON contains NaN")
            if abs(obj) == float("inf"):
                raise ValueError("JSON contains Infinity")
        elif isinstance(obj, dict):
            for value in obj.values():
                check_no_nan_or_inf(value)
        elif isinstance(obj, list):
            for item in obj:
                check_no_nan_or_inf(item)

    try:
        check_no_nan_or_inf(content)
    except ValueError as e:
        raise ValueError(f"{file_path} contains {e}")

    return content

def _validate_output_path(output_path: Path) -> bool:
    """Validate an output file path.

    Args:
        output_path: Path to validate.

    Returns:
        True if valid, False otherwise.
    """
    # Check if path exists
    if output_path.exists():
        print(f"Error: Output file {output_path} already exists", file=sys.stderr)
        return False

    # Check if parent directory exists
    parent = output_path.parent
    if not parent.exists():
        print(f"Error: Parent directory {parent} does not exist", file=sys.stderr)
        return False

    # Check if path is a directory
    if output_path.is_dir():
        print(f"Error: {output_path} is a directory", file=sys.stderr)
        return False

    return True

def _write_json_output(output_path: Path, data: dict[str, Any], created_files: list[Path]) -> bool:
    """Write comparison results to a JSON file.

    Args:
        output_path: Path to the output file.
        data: Comparison results to write.

    Returns:
        True if successful, False otherwise.
    """
    # First check for non-finite values in the data
    def check_no_nan_or_inf(obj: Any) -> None:
        if isinstance(obj, float):
            if obj != obj:  # NaN check
                raise ValueError("JSON contains NaN")
            if abs(obj) == float("inf"):
                raise ValueError("JSON contains Infinity")
        elif isinstance(obj, dict):
            for value in obj.values():
                check_no_nan_or_inf(value)
        elif isinstance(obj, list):
            for item in obj:
                check_no_nan_or_inf(item)

    try:
        check_no_nan_or_inf(data)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return False

    # Create the file exclusively
    try:
        file_obj = output_path.open("x", encoding="utf-8")
        created_files.append(output_path)
    except Exception as e:
        print(f"Error: Failed to create JSON output file {output_path}: {e}", file=sys.stderr)
        return False

    # Write the content
    try:
        with file_obj:
            json.dump(data, file_obj, indent=2, ensure_ascii=False, allow_nan=False)
            file_obj.flush()
            os.fsync(file_obj.fileno())
        return True
    except Exception as e:
        print(f"Error: Failed to write JSON output to {output_path}: {e}", file=sys.stderr)
        return False

def _write_markdown_output(output_path: Path, comparison: dict[str, Any], created_files: list[Path]) -> bool:
    """Write comparison results to a Markdown file.

    Args:
        output_path: Path to the output file.
        comparison: Comparison results to write.

    Returns:
        True if successful, False otherwise.
    """
    # Create the file exclusively
    try:
        file_obj = output_path.open("x", encoding="utf-8")
        created_files.append(output_path)
    except Exception as e:
        print(f"Error: Failed to create Markdown output file {output_path}: {e}", file=sys.stderr)
        return False

    # Write the content
    try:
        with file_obj:
            file_obj.write("# Cross-Model Benchmark Comparison\n\n")
            file_obj.write(f"**Left Model:** {comparison['left_model']}\n")
            file_obj.write(f"**Right Model:** {comparison['right_model']}\n")
            file_obj.write(f"**Benchmark Profile:** {comparison['profile']}\n")
            file_obj.write(f"**Dataset Kind:** {comparison['dataset_kind']}\n\n")

            file_obj.write("## Summary\n\n")
            file_obj.write(f"- **Paired Completed Jobs:** {comparison['paired_jobs']}\n")
            file_obj.write(f"- **Left Complete Answers:** {comparison['left_complete_answers']}\n")
            file_obj.write(f"- **Right Complete Answers:** {comparison['right_complete_answers']}\n\n")

            file_obj.write("## Metrics Comparison\n\n")
            file_obj.write("| Metric | Left Mean | Right Mean | Delta | Valid Pairs |\n")
            file_obj.write("|--------|-----------|------------|-------|-------------|\n")

            for metric in ["generation_speed", "client_seconds", "generated_tokens"]:
                metric_data = comparison["metrics"][metric]
                left_mean = metric_data["left_mean"] if metric_data["left_mean"] is not None else "N/A"
                right_mean = metric_data["right_mean"] if metric_data["right_mean"] is not None else "N/A"
                delta = metric_data["delta"] if metric_data["delta"] is not None else "N/A"
                pairs = metric_data["pairs"]

                file_obj.write(f"| {metric} | {left_mean} | {right_mean} | {delta} | {pairs} |\n")
            file_obj.flush()
            os.fsync(file_obj.fileno())
        return True
    except Exception as e:
        print(f"Error: Failed to write Markdown output to {output_path}: {e}", file=sys.stderr)
        return False

def main(argv: list[str] | None = None) -> int:
    """Main entry point for the CLI.

    Args:
        argv: Command-line arguments. If None, uses sys.argv.

    Returns:
        Exit code (0 for success, non-zero for failure).
    """
    parser = argparse.ArgumentParser(
        description="Compare two cross-model benchmark evaluation reports"
    )
    parser.add_argument(
        "--left",
        type=Path,
        required=True,
        help="Path to the left model's evaluation report (JSON)",
    )
    parser.add_argument(
        "--right",
        type=Path,
        required=True,
        help="Path to the right model's evaluation report (JSON)",
    )
    parser.add_argument(
        "--json-output",
        type=Path,
        required=True,
        help="Path to write JSON output",
    )
    parser.add_argument(
        "--markdown-output",
        type=Path,
        required=True,
        help="Path to write Markdown output",
    )

    try:
        args = parser.parse_args(argv)
    except SystemExit as error:
        return int(error.code)

    # Validate input files
    if not args.left.exists():
        print(f"Error: Input file {args.left} does not exist", file=sys.stderr)
        return 1
    if not args.right.exists():
        print(f"Error: Input file {args.right} does not exist", file=sys.stderr)
        return 1

    # Check for identical input paths
    if args.left.resolve() == args.right.resolve():
        print("Error: Left and right input paths must be different", file=sys.stderr)
        return 1

    # Check for identical output paths
    if args.json_output and args.markdown_output:
        if args.json_output.resolve() == args.markdown_output.resolve():
            print("Error: JSON and Markdown output paths must be different", file=sys.stderr)
            return 1

    # Read input files
    try:
        left_report = _read_json_file(args.left)
        right_report = _read_json_file(args.right)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    # Validate output paths before comparison
    output_paths = []
    if args.json_output:
        if not _validate_output_path(args.json_output):
            return 1
        output_paths.append(args.json_output)
    if args.markdown_output:
        if not _validate_output_path(args.markdown_output):
            return 1
        output_paths.append(args.markdown_output)

    # Check that outputs aren't the same as inputs
    if args.json_output and args.json_output.resolve() in (args.left.resolve(), args.right.resolve()):
        print("Error: JSON output path cannot be the same as input paths", file=sys.stderr)
        return 1
    if args.markdown_output and args.markdown_output.resolve() in (args.left.resolve(), args.right.resolve()):
        print("Error: Markdown output path cannot be the same as input paths", file=sys.stderr)
        return 1

    # Perform comparison
    try:
        comparison = compare_model_reports(left_report, right_report)
    except ValueError as e:
        print(f"Error: Comparison failed: {e}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"Error: Unexpected error during comparison: {e}", file=sys.stderr)
        return 1

    # Track files immediately after exclusive creation.
    created_files: list[Path] = []
    success = _write_json_output(args.json_output, comparison, created_files)
    if success:
        success = _write_markdown_output(
            args.markdown_output, comparison, created_files
        )

    if not success:
        for file_path in reversed(created_files):
            try:
                file_path.unlink()
            except OSError as error:
                print(f"Error: Cannot clean up {file_path}: {error}", file=sys.stderr)
        return 1

    return 0

if __name__ == "__main__":
    sys.exit(main())
