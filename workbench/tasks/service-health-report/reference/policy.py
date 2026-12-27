import json


def parse_policy(text):
    """Validate and normalize configured service names."""
    if not isinstance(text, str):
        raise ValueError("Policy must be a string.")

    config = json.loads(text)

    if not isinstance(config, dict) or set(config) != {"services"}:
        raise ValueError("Invalid policy object.")

    services = config["services"]

    if not isinstance(services, list):
        raise ValueError("Services must be a list.")

    names = set()

    for item in services:
        if not isinstance(item, str):
            raise ValueError("Service name must be a string.")

        name = item.strip()

        if not name or name in names:
            raise ValueError("Invalid or duplicate service name.")

        names.add(name)

    return sorted(names)
