def summarize_checks(records):
    states = {}

    for record in records:
        if not isinstance(record, dict):
            continue

        service = record.get("service")
        status = record.get("status")

        if not isinstance(service, str):
            continue

        service = service.strip()

        if not service:
            continue

        if status not in ("up", "down"):
            continue

        states[service] = status

    unhealthy_services = sorted(
        service
        for service, status in states.items()
        if status == "down"
    )

    return {
        "total": len(states),
        "healthy": len(states) - len(unhealthy_services),
        "unhealthy": len(unhealthy_services),
        "unhealthy_services": unhealthy_services,
    }
