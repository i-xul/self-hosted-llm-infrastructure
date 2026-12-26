def summarize_checks(records):
    total = len(records)

    healthy = sum(
        1 for record in records
        if record.get("status") == "up"
    )

    unhealthy_services = [
        record["service"]
        for record in records
        if record.get("status") == "down"
    ]

    return {
        "total": total,
        "healthy": healthy,
        "unhealthy": total - healthy,
        "unhealthy_services": unhealthy_services,
    }
