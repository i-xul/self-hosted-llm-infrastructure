import policy


def build_health_report(policy_text, observations):
    """Build a report from service observations."""
    services = policy.parse_policy(policy_text)
    latest = {}

    for item in observations:
        if isinstance(item, dict):
            if item.get("name") in services:
                latest[item["name"]] = item

    rows = []
    counts = {"up": 0, "down": 0, "unknown": 0}

    for name in services:
        item = latest.get(name, {})
        status = item.get("status", "unknown")

        rows.append({
            "name": name,
            "status": status,
            "timestamp": item.get("timestamp"),
        })

        if status in counts:
            counts[status] += 1

    return {"services": rows, "counts": counts}
