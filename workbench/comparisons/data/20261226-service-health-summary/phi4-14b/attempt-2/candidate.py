def summarize_checks(records):
    latest_records = {}
    
    for record in records:
        if isinstance(record, dict) and "service" in record and "status" in record:
            service = record["service"]
            status = record["status"]
            
            if isinstance(service, str) and service.strip() and status in {"up", "down"}:
                service = service.strip()
                if service not in latest_records:
                    latest_records[service] = status
    
    total = len(latest_records)
    healthy = sum(1 for status in latest_records.values() if status == "up")
    unhealthy_services = sorted(
        service for service, status in latest_records.items() if status == "down"
    )
    
    return {
        "total": total,
        "healthy": healthy,
        "unhealthy": total - healthy,
        "unhealthy_services": unhealthy_services,
    }
