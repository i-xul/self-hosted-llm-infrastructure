def summarize_checks(records):
    service_states = {}
    for record in records:
        if isinstance(record, dict) and "service" in record and "status" in record:
            service = record["service"].strip()
            status = record["status"]
            if isinstance(service, str) and len(service) > 0 and status in ("up", "down"):
                service_states[service] = status
    
    total = len(service_states)
    healthy = sum(1 for status in service_states.values() if status == "up")
    unhealthy = total - healthy
    unhealthy_services = sorted([service for service, status in service_states.items() if status == "down"])

    return {
        "total": total,
        "healthy": healthy,
        "unhealthy": unhealthy,
        "unhealthy_services": unhealthy_services,
    }
