import policy


def build_health_report(policy_text, observations):
    """Build a normalized report from the latest valid observations."""
    services = policy.parse_policy(policy_text)

    if not isinstance(observations, list):
        raise ValueError("Observations must be a list.")

    configured = set(services)
    latest = {}

    for item in observations:
        if not isinstance(item, dict):
            continue

        name = item.get("name")
        status = item.get("status")
        timestamp = item.get("timestamp")

        if not isinstance(name, str):
            continue

        name = name.strip()

        if name not in configured:
            continue

        if status not in ("up", "down"):
            continue

        if type(timestamp) is not int or timestamp < 0:
            continue

        previous = latest.get(name)

        if previous is None or timestamp >= previous["timestamp"]:
            latest[name] = {
                "name": name,
                "status": status,
                "timestamp": timestamp,
            }

    rows = []
    counts = {"up": 0, "down": 0, "unknown": 0}

    for name in sorted(services):
        row = latest.get(name, {
            "name": name,
            "status": "unknown",
            "timestamp": None,
        })

        rows.append(row)
        counts[row["status"]] += 1

    return {
        "services": rows,
        "counts": counts,
    }
