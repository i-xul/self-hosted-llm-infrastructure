import json


def unique_object(pairs):
    """Reject duplicate keys in JSON objects."""

    result = {}

    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key.")

        result[key] = value

    return result


def normalized_string(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected a non-empty string.")

    return value.strip()


def bounded_integer(value, minimum, maximum):
    if type(value) is not int:
        raise ValueError("Expected an integer.")

    if not minimum <= value <= maximum:
        raise ValueError("Integer outside allowed range.")

    return value


def parse_service_config(text):
    if not isinstance(text, str):
        raise ValueError("Expected a JSON string.")

    config = json.loads(
        text,
        object_pairs_hook=unique_object,
    )

    if not isinstance(config, dict):
        raise ValueError("Expected a configuration object.")

    if set(config) - {"version", "services"}:
        raise ValueError("Unknown configuration field.")

    version = bounded_integer(
        config.get("version", 1),
        1,
        1,
    )

    records = config.get("services")

    if not isinstance(records, list):
        raise ValueError("Expected a services list.")

    required = {"name", "host", "port"}
    allowed = required | {"enabled", "timeout"}

    names = set()
    services = []

    for service in records:
        if not isinstance(service, dict):
            raise ValueError("Expected a service object.")

        keys = set(service)

        if not required <= keys or keys - allowed:
            raise ValueError("Invalid service fields.")

        name = normalized_string(service["name"])
        host = normalized_string(service["host"])

        if name in names:
            raise ValueError("Duplicate service name.")

        port = bounded_integer(
            service["port"],
            1,
            65535,
        )

        enabled = service.get("enabled", True)

        if type(enabled) is not bool:
            raise ValueError("Expected a boolean.")

        timeout = bounded_integer(
            service.get("timeout", 10),
            1,
            120,
        )

        names.add(name)

        services.append({
            "name": name,
            "host": host,
            "port": port,
            "enabled": enabled,
            "timeout": timeout,
        })

    services.sort(key=lambda service: service["name"])

    return {
        "version": version,
        "services": services,
    }
