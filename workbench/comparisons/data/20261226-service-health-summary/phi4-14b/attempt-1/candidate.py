def summarize_checks(records):
    latest_records = {}
    
    for record in records:
        if isinstance(record, dict) and "service" in record and "status" in record:
            service = record["service"].strip()
            status = record["status"]
            
            if service and status in {"up", "down"}:
                if service not in latest_records or latest_records[service][1] < records.index(record):
                    latest_records[service] = (status, records.index(record))
    
    total = len(latest_records)
    healthy = sum(1 for status, _ in latest_records.values() if status == "up")
    unhealthy_services = sorted(
        service for service, (status, _) in latest_records.items() if status == "down"
    )
    
    return {
        "total": total,
        "healthy": healthy,
        "unhealthy": total - healthy,
        "unhealthy_services": unhealthy_services,
    }
