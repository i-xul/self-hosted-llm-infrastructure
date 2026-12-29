"""Resource-aware routing for unified coding evaluations."""

import argparse
import json

from pathlib import Path

from workbench.evaluation_engine import local_identity, NUM_CTX
from workbench.evaluation_repair import (
    prepare_repair,
    run_self_repair,
)
from workbench.repository_model_profiles import (
    ROUTING_PROFILES,
    select_models,
)
from workbench.resource_admission import (
    evaluate_admission,
    read_snapshot,
    generate_guarded_profile_local,
)


def route_repair(
    root,
    catalog,
    checkpoint,
    acceptance,
    output_dir,
    *,
    profile="quality-fallback",
    max_attempts=2,
    snapshot_reader=read_snapshot,
    identity=local_identity,
    generate=generate_guarded_profile_local,
):
    """Select a safe alternative model and stop at source review."""

    if (
        isinstance(max_attempts, bool)
        or not isinstance(max_attempts, int)
        or not 1 <= max_attempts <= 3
    ):
        raise ValueError("Repair attempts must be between 1 and 3.")

    models = select_models(profile=profile)

    prepared = prepare_repair(
        root, catalog, checkpoint, acceptance
    )

    source_model = prepared["plan"]["model"]

    alternatives = list(dict.fromkeys(
        model for model in models
        if model != source_model
    ))

    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=False)

    decisions = []
    attempts = []

    def finish(status, selected=None):

        report = {
            "status": status,
            "profile": profile,
            "source_model": source_model,
            "source_parent": prepared["parent"],
            "alternatives": alternatives,
            "selected_model": selected,
            "attempt_count": len(attempts),
            "generation_count": sum(
                row.get("generation_started") is True
                for row in attempts
            ),
            "decisions": decisions,
            "attempts": attempts,
            "candidate_executed": False,
            "escalation_required": status not in {
                "already_accepted",
                "review_required",
            },
            "cloud_api_requests": 0,
        }

        with (output / "routing.json").open(
            "x", encoding="utf-8"
        ) as file:
            json.dump(
                report,
                file,
                indent=2,
                ensure_ascii=False,
            )
            file.write("\n")

        return report

    if prepared["status"] == "already_accepted":
        return finish("already_accepted")

    if not alternatives:
        return finish("no_alternative_model")

    for model in alternatives:

        if len(attempts) >= max_attempts:
            break

        decision = evaluate_admission(
            model,
            snapshot_reader(),
            num_ctx=NUM_CTX,
        )

        decisions.append(decision)

        if not decision["admitted"]:
            continue

        attempt_checkpoint = (
            output / f"attempt-{len(attempts) + 1}.sqlite3"
        )

        result = run_self_repair(
            root,
            catalog,
            checkpoint,
            acceptance,
            attempt_checkpoint,
            repair_model=model,
            identity=identity,
            generate=generate,
        )

        attempts.append({
            **result,
            "attempt": len(attempts) + 1,
            "model": model,
            "checkpoint": str(attempt_checkpoint),
        })

        status = result["status"]

        if status == "review_required":
            return finish(status, selected=model)

        if status not in {
            "invalid_candidate",
            "unchanged_candidate",
            "resource_blocked",
        }:
            raise RuntimeError(
                f"Unexpected repair status: {status}"
            )

    if not attempts or all(
        row["status"] == "resource_blocked"
        for row in attempts
    ):
        return finish("resource_blocked")

    return finish("local_repair_exhausted")


def main():
    parser = argparse.ArgumentParser(
        description="Resource-aware local cross-model repair."
    )

    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--acceptance", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)

    parser.add_argument(
        "--profile",
        choices=tuple(ROUTING_PROFILES),
        default="quality-fallback",
    )

    parser.add_argument(
        "--max-attempts",
        type=int,
        default=2,
    )

    args = parser.parse_args()

    root = Path(__file__).resolve().parents[1]

    catalog = json.loads(
        (root / "workbench/evaluation_catalog.json")
        .read_text(encoding="utf-8")
    )

    acceptance = json.loads(
        args.acceptance.read_text(encoding="utf-8")
    )

    result = route_repair(
        root,
        catalog,
        args.checkpoint,
        acceptance,
        args.output,
        profile=args.profile,
        max_attempts=args.max_attempts,
    )

    print(json.dumps(result, indent=2, ensure_ascii=False))

    return (
        2 if result["escalation_required"] else 0
    )


if __name__ == "__main__":
    raise SystemExit(main())
