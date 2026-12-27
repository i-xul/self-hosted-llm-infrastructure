import json


def parse_service_config(text):
    """Parse a service configuration."""

    config = json.loads(text)
    services = []

    for service in config["services"]:
        services.append({
            "name": service["name"],
            "host": service["host"],
            "port": service["port"],
            "enabled": service.get("enabled", True),
            "timeout": service.get("timeout", 10),
        })

    return {
        "version": config.get("version", 1),
        "services": services,
    }
