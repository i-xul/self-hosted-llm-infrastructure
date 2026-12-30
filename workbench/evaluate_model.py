"""Unified local model evaluation command-line interface."""

import argparse
import json
from pathlib import Path

from workbench.evaluation_engine import run_prompt_jobs

from workbench.evaluation_resources import (
    check_evaluation_resources,
    calibrate_evaluation_model,
)

from workbench.evaluation_checkpoint import (
    checkpoint_summary,
    initialize_checkpoint,
)

from workbench.evaluation_catalog import (
    PROFILES,
    build_plan,
)


ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "workbench/evaluation_catalog.json"


def main():
    parser = argparse.ArgumentParser(
        description="Unified local language model evaluation"
    )

    parser.add_argument("--model", required=True)

    parser.add_argument(
        "--profile",
        choices=tuple(PROFILES),
        default="standard",
    )

    mode = parser.add_mutually_exclusive_group(required=True)

    mode.add_argument(
        "--plan",
        action="store_true",
        help="Create a verified evaluation plan without inference.",
    )

    mode.add_argument(
        "--run",
        action="store_true",
        help="Execute supported evaluation jobs.",
    )

    mode.add_argument(
        "--resource-check",
        action="store_true",
        help="Evaluate resource readiness without inference.",
    )

    mode.add_argument(
        "--calibrate",
        action="store_true",
        help="Execute one bounded resource calibration.",
    )

    parser.add_argument(
        "--workload-registry",
        type=Path,
        help="Explicit registry-backed benchmark execution.",
    )

    parser.add_argument("--metadata", type=Path)

    parser.add_argument("--calibration-registry", type=Path)

    parser.add_argument("--resource-output", type=Path)

    parser.add_argument(
        "--coding-only",
        action="store_true",
        help="Generate supported coding candidates for human review.",
    )

    parser.add_argument(
        "--coding-case",
        help="Select one supported coding case.",
    )

    parser.add_argument("--include-thinking", action="store_true",
                        help="Enable capability-checked Full thinking jobs.")
    parser.add_argument("--thinking-only", action="store_true",
                        help="Run only Full thinking jobs, using the same checkpoint policy.")
    parser.add_argument("--thinking-registry", type=Path,
                        help="Separate thinking-on workload calibration registry.")

    parser.add_argument("--max-jobs", type=int, default=1)

    parser.add_argument("--time-budget-minutes", type=float)

    parser.add_argument(
        "--checkpoint",
        type=Path,
        help="Create or reopen a persistent evaluation checkpoint.",
    )

    parser.add_argument("--tokenizer-report", type=Path)
    parser.add_argument("--tokenizer-executable", type=Path)
    parser.add_argument("--tokenizer-model-root", type=Path)

    args = parser.parse_args()

    if args.include_thinking or args.thinking_only or args.thinking_registry is not None:
        if not args.run or args.profile != "full":
            parser.error("Thinking execution requires --run --profile full.")
        if args.thinking_only and args.coding_only:
            parser.error("--thinking-only cannot be combined with --coding-only.")

    tokenizer_options = (
        args.tokenizer_report,
        args.tokenizer_executable,
        args.tokenizer_model_root,
    )

    qualification = None

    if any(option is not None for option in tokenizer_options):
        if not all(option is not None for option in tokenizer_options):
            parser.error("All three tokenizer options are required.")

        if not args.run or args.workload_registry is None:
            parser.error(
                "Tokenizer options require --run and --workload-registry."
            )

        from workbench.evaluation_tokenizer import TokenizerQualification

        qualification = TokenizerQualification(*tokenizer_options)

    if args.workload_registry is not None and not args.run:
        parser.error("--workload-registry requires --run.")

    if args.coding_only and not args.run:
        parser.error("--coding-only requires --run.")

    if args.coding_case and not args.coding_only:
        parser.error("--coding-case requires --coding-only.")

    catalog = json.loads(
        CATALOG.read_text(encoding="utf-8")
    )

    plan = build_plan(
        ROOT,
        catalog,
        args.model,
        args.profile,
    )

    if args.resource_check or args.calibrate:
        if args.metadata is None or args.calibration_registry is None:
            parser.error(
                "Resource modes require --metadata and "
                "--calibration-registry."
            )

        if args.checkpoint is not None:
            parser.error("Resource modes do not modify checkpoints.")

        metadata = json.loads(
            args.metadata.read_text(encoding="utf-8")
        )

        if args.calibrate:
            if args.resource_output is None:
                parser.error("--calibrate requires --resource-output.")

            report = calibrate_evaluation_model(
                metadata,
                args.calibration_registry,
                args.model,
                args.resource_output,
            )

        else:
            report = check_evaluation_resources(
                metadata,
                args.calibration_registry,
                args.model,
            )

        print(json.dumps(report, indent=2, ensure_ascii=False))

        if args.calibrate:
            return 0 if report["status"] == "measurement_completed" else 2

        return 0

    if (
        args.metadata is not None
        or args.calibration_registry is not None
        or args.resource_output is not None
    ):
        parser.error("Resource options require a resource mode.")

    if args.run:
        if args.checkpoint is None:
            parser.error("--run requires --checkpoint.")

        report = run_prompt_jobs(
            ROOT,
            catalog,
            plan,
            args.checkpoint,
            max_jobs=args.max_jobs,
            **({"coding_only": True} if args.coding_only else {}),
            **({"coding_case": args.coding_case} if args.coding_case else {}),
            time_budget_minutes=args.time_budget_minutes,
            **({"include_thinking": True} if args.include_thinking else {}),
            **({"thinking_only": True} if args.thinking_only else {}),
            **({"thinking_registry": args.thinking_registry}
               if args.thinking_registry is not None else {}),
            **(
                {"tokenizer_qualification": qualification}
                if qualification is not None else {}
            ),
            **(
                {"workload_registry": args.workload_registry}
                if args.workload_registry is not None else {}
            ),
        )

        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 2 if report["error"] else 0

    if args.checkpoint is not None:
        created = initialize_checkpoint(args.checkpoint, plan)
        plan["checkpoint"] = {
            "path": str(args.checkpoint),
            "created": created,
            "progress": checkpoint_summary(args.checkpoint),
        }

    print(json.dumps(plan, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    raise SystemExit(main())
