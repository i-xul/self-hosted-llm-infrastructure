import json


def parse_policy(text):
    """Read the configured service names."""
    config = json.loads(text)
    return config["services"]
