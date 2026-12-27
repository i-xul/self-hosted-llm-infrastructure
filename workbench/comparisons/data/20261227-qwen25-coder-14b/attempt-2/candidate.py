def summarize_checks(records):
    valid_records = {}
    
    for record in records:
        if record is None:
            continue
        
        service = record.get("service", "").strip()
        status = record.get("status")
        
        if service and status in {"up", "down"}:
            valid_records[service] = status
    
    total = len(valid_records)
    healthy = sum(1 for status in valid_records.values() if status == "up")
    unhealthy = total - healthy
    unhealthy_services = sorted([service for service, status in valid_records.items() if status == "down"])
    
    return {
        "total": total,
        "healthy": healthy,
        "unhealthy": unhealthy,
        "unhealthy_services": unhealthy_services,
    }
