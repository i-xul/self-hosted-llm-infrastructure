"""Evaluate incremental test value using mutation evidence."""


def evaluate_mutation_quality(
    records,
    *,
    expected_mutation_ids,
    original_tests,
    additional_tests,
):
    """Evaluate mutation evidence without authorizing repository changes."""

    expected = set(expected_mutation_ids)
    original = set(original_tests)
    additional = set(additional_tests)

    if not expected or not original or not additional:
        raise ValueError("Expected mutations and test groups are required.")

    if original.intersection(additional):
        raise ValueError("Test groups overlap.")

    seen = set()
    invalid = []
    valid = []

    for row in records:
        mutation_id = row["mutation_id"]

        if mutation_id not in expected:
            raise ValueError(
                f"Unexpected mutation: {mutation_id}"
            )

        if mutation_id in seen:
            raise ValueError(
                f"Duplicate mutation: {mutation_id}"
            )

        seen.add(mutation_id)

        if type(row["valid_experiment"]) is not bool:
            raise ValueError("Invalid experiment flag.")

        if not row["valid_experiment"]:
            invalid.append(mutation_id)
            continue

        original_failed = set(row["original_failed_tests"])
        additional_failed = set(row["additional_failed_tests"])

        if not original_failed.issubset(original):
            raise ValueError("Unknown original test identity.")

        if not additional_failed.issubset(additional):
            raise ValueError("Unknown additional test identity.")

        if (
            row["original_failure_count"] != len(original_failed)
            or row["additional_failure_count"] != len(additional_failed)
        ):
            raise ValueError("Inconsistent failure count.")

        original_detected = bool(original_failed)
        additional_detected = bool(additional_failed)

        if original_detected and additional_detected:
            classification = "both_detected"
        elif original_detected:
            classification = "original_only"
        elif additional_detected:
            classification = "additional_only"
        else:
            classification = "survived"

        if (
            row["original_detected"] is not original_detected
            or row["additional_detected"] is not additional_detected
            or row["classification"] != classification
        ):
            raise ValueError("Inconsistent mutation classification.")

        valid.append({
            "mutation_id": mutation_id,
            "classification": classification,
            "original_detected": original_detected,
            "additional_detected": additional_detected,
        })

    missing = sorted(expected - seen)
    complete = not invalid and not missing

    original_killed = sum(
        row["original_detected"] for row in valid
    )

    additional_killed = sum(
        row["additional_detected"] for row in valid
    )

    combined_killed = sum(
        row["original_detected"] or row["additional_detected"]
        for row in valid
    )

    incremental = sorted(
        row["mutation_id"]
        for row in valid
        if row["classification"] == "additional_only"
    )

    survived = sorted(
        row["mutation_id"]
        for row in valid
        if row["classification"] == "survived"
    )

    if not complete:
        status = "inconclusive"
    elif incremental:
        status = "incremental_value_detected"
    else:
        status = "no_demonstrated_incremental_value"

    def score(count):
        return (
            round(100 * count / len(valid), 2)
            if valid else None
        )

    return {
        "status": status,
        "evidence_complete": complete,
        "expected_mutations": len(expected),
        "valid_mutations": len(valid),
        "invalid_mutations": sorted(invalid),
        "missing_mutations": missing,
        "original_tests": len(original),
        "additional_tests": len(additional),
        "original_detected": original_killed,
        "additional_detected": additional_killed,
        "combined_detected": combined_killed,
        "original_mutation_score": score(original_killed),
        "additional_mutation_score": score(additional_killed),
        "combined_mutation_score": score(combined_killed),
        "incremental_detection_count": len(incremental),
        "incremental_mutations": incremental,
        "surviving_mutations": survived,
        "manual_quality_review_required": True,
        "automatic_merge_authorized": False,
    }
