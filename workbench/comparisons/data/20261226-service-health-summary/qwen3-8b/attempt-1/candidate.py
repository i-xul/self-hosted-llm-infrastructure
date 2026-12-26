def summarize_checks(records):
    valid_records = []
    service_status = {}

    for record in records:
        if not isinstance(record, dict):
            continue
        service = record.get("service")
        status = record.get("status")
        if not service or not isinstance(service, str) or not service.strip():
            continue
        if status not in ("up", "down"):
            continue
        valid_records.append(record)
        service = service.strip()
        if service in service_status:
            if service_status[service] is None:
                service_status[service] = status
        else:
            service_status[service] = status

    total = len(service_status)
    healthy = sum(1 for status in service_status.values() if status == "up")
    unhealthy_services = sorted(service for service, status in service_status.items() if status == "down")

    return {
        "total": total,
        "healthy": healthy,
        "unhealthy": total - healthy,
        "unhealthy_services": unhealthy_services
    }
