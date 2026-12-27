import json


def parse_service_config(text):
    config = json.loads(text)
    if "services" not in config:
        raise ValueError("Missing 'services' field")
    if "version" in config and config["version"] != 1:
        raise ValueError("Unsupported version")
    version = config.get("version", 1)
    if version != 1:
        raise ValueError("Unsupported version")
    services = []
    for service in config["services"]:
        if "name" not in service or "host" not in service or "port" not in service:
            raise ValueError("Missing required fields in service")
        if not isinstance(service["name"], str) or not isinstance(service["host"], str):
            raise ValueError("Invalid type for name or host")
        name = service["name"].strip()
        host = service["host"].strip()
        if not name or not host:
            raise ValueError("Name or host cannot be empty after trimming")
        if name in [s["name"] for s in services]:
            raise ValueError("Duplicate service name")
        if not isinstance(service["port"], int) or service["port"] < 1 or service["port"] > 65535:
            raise ValueError("Invalid port number")
        if "enabled" in service:
            if not isinstance(service["enabled"], bool):
                raise ValueError("Invalid type for enabled")
        if "timeout" in service:
            if not isinstance(service["timeout"], int) or service["timeout"] < 1 or service["timeout"] > 120:
                raise ValueError("Invalid timeout value")
        for key in service:
            if key not in ["name", "host", "port", "enabled", "timeout"]:
                raise ValueError(f"Unknown field: {key}")
        services.append({
            "name": name,
            "host": host,
            "port": service["port"],
            "enabled": service.get("enabled", True),
            "timeout": service.get("timeout", 10),
        })
    services.sort(key=lambda x: x["name"])
    return {
        "version": version,
        "services": services,
    }
