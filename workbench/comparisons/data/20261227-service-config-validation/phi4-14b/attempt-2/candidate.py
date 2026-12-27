import json

def parse_service_config(text):
    """Parse a service configuration."""

    def validate_and_normalize_service(service):
        name = service["name"].strip()
        host = service["host"].strip()

        if not name or not host:
            raise ValueError("Service name and host must be non-empty after trimming whitespace.")

        port = service["port"]
        if not isinstance(port, int) or not (1 <= port <= 65535):
            raise ValueError("Port must be an integer between 1 and 65535 inclusive.")

        enabled = service.get("enabled", True)
        if not isinstance(enabled, bool):
            raise ValueError("Enabled must be a boolean.")

        timeout = service.get("timeout", 10)
        if not isinstance(timeout, int) or not (1 <= timeout <= 120):
            raise ValueError("Timeout must be an integer between 1 and 120 inclusive.")

        return {
            "name": name,
            "host": host,
            "port": port,
            "enabled": enabled,
            "timeout": timeout,
        }

    if not isinstance(text, str):
        raise ValueError("Input must be a string.")

    config = json.loads(text)

    if not isinstance(config, dict):
        raise ValueError("Root must be a JSON object.")

    if "services" not in config or not isinstance(config["services"], list):
        raise ValueError("Services must be a required list.")

    services = config["services"]
    seen_names = set()

    validated_services = []
    for service in services:
        if not isinstance(service, dict):
            raise ValueError("Each service must be a JSON object.")

        if len(service) != len(set(service.keys())):
            raise ValueError("Duplicate keys in service object are not allowed.")

        required_keys = {"name", "host", "port"}
        if not required_keys.issubset(service.keys()):
            raise ValueError("Each service must contain name, host, and port fields.")

        if any(key not in {"name", "host", "port", "enabled", "timeout"} for key in service.keys()):
            raise ValueError("Unknown service fields are not allowed.")

        validated_service = validate_and_normalize_service(service)

        if validated_service["name"] in seen_names:
            raise ValueError("Service names must be unique after whitespace removal.")
        seen_names.add(validated_service["name"])

        validated_services.append(validated_service)

    version = config.get("version")
    if version is not None and (not isinstance(version, int) or version != 1):
        raise ValueError("Only version 1 is supported.")

    if version is None:
        version = 1

    if any(key for key in config.keys() if key not in {"services", "version"}):
        raise ValueError("Unknown root fields are not allowed.")

    validated_services.sort(key=lambda s: s["name"])

    return {
        "version": version,
        "services": validated_services,
    }
