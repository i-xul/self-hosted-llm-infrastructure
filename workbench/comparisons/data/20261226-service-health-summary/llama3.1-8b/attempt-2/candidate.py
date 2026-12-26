def summarize_checks(records):
    services = {}

    for record in records:
        service = record.get("service", "").strip()
        status = record.get("status")

        if status not in ["up", "down"]:
            continue

        if service not in services or (status == "up" and services[service] == "down") or (status == "down" and services[service] == "up"):
            services[service] = status

    total = len(services)
    healthy = sum(1 for service, status in services.items() if status == "up")
    unhealthy_services = sorted([service for service, status in services.items() if status == "down"])

    return {
        "total": total,
        "healthy": healthy,
        "unhealthy": total - healthy,
        "unhealthy_services": unhealthy_services,
    }
