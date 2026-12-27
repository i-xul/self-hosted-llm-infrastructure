import json


def parse_service_config(text):
    """Parse a service configuration."""

    try:
        config = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON: {e}")
    except TypeError as e:
        raise ValueError(f"Invalid input: must be a string. {e}")

    if not isinstance(config, dict):
        raise ValueError("Invalid root type: must be a JSON object")

    if "version" in config:
        if not isinstance(config["version"], int):
            raise ValueError("Invalid version type: must be an integer")
        if config["version"] != 1:
            raise ValueError("Unsupported version: only version 1 is supported")
    else:
        config["version"] = 1

    if "services" not in config:
        raise ValueError("Missing services field")

    if not isinstance(config["services"], list):
        raise ValueError("Invalid services type: must be a list")

    version = config["version"]

    services_list = []
    names = set()

    for service in config["services"]:
        if not isinstance(service, dict):
            raise ValueError("Invalid service type: must be a JSON object")

        if any(k in config for k in ["unknown1", "unknown2"]):
            raise ValueError("Unknown root fields are not allowed")

        # Validate service fields
        if "name" not in service or "host" not in service or "port" not in service:
            raise ValueError("Missing required service fields")

        name = service["name"]
        host = service["host"]
        port = service["port"]

        if not isinstance(name, str) or not name.strip():
            raise ValueError("Invalid name: must be a non-empty string")

        if not isinstance(host, str) or not host.strip():
            raise ValueError("Invalid host: must be a non-empty string")

        if not isinstance(port, int) or not (1 <= port <= 65535):
            raise ValueError("Invalid port: must be an integer between 1 and 65535")

        if name in names:
            raise ValueError("Duplicate service name")
        names.add(name)

        enabled = service.get("enabled", True)
        if not isinstance(enabled, bool):
            if isinstance(enabled, (int, float, str)):
                raise ValueError("Invalid enabled type: must be a boolean")
            else:
                raise ValueError("Invalid enabled type: must be a boolean")

        timeout = service.get("timeout", 10)
        if not isinstance(timeout, int) or not (1 <= timeout <= 120):
            raise ValueError("Invalid timeout type: must be an integer between 1 and 120")

        if any(k in service for k in ["unknown1", "unknown2"]):
            raise ValueError("Unknown service fields are not allowed")

        services_list.append({
            "name": name,
            "host": host,
            "port": port,
            "enabled": enabled,
            "timeout": timeout,
        })

    services_list.sort(key=lambda s: s["name"])

    return {
        "version": version,
        "services": services_list,
    }
