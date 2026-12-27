import json

def parse_service_config(text):
    """Parse a service configuration."""
    
    if not isinstance(text, str):
        raise ValueError("Input must be a string")
    
    try:
        config = json.loads(text)
    except json.JSONDecodeError:
        raise ValueError("Invalid JSON")
    
    # Validate root fields
    if "services" not in config:
        raise ValueError("Missing 'services' field")
    if "version" in config:
        if not isinstance(config["version"], int):
            raise ValueError("Invalid 'version' field type")
        if config["version"] != 1:
            raise ValueError("Unsupported 'version'")
    if len(config) > 2 or (len(config) == 2 and "version" not in config):
        raise ValueError("Unknown root fields")
    
    services = []
    seen_names = set()
    
    for service in config["services"]:
        # Validate service fields
        if not isinstance(service, dict):
            raise ValueError("Service must be a JSON object")
        if len(service) > 5 or len(service) < 3:
            raise ValueError("Unknown service fields")
        
        name = service.get("name")
        host = service.get("host")
        port = service.get("port")
        enabled = service.get("enabled", True)
        timeout = service.get("timeout", 10)
        
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Invalid 'name' field")
        if not isinstance(host, str) or not host.strip():
            raise ValueError("Invalid 'host' field")
        if not isinstance(port, int) or not (1 <= port <= 65535):
            raise ValueError("Invalid 'port' field")
        if not isinstance(enabled, bool):
            raise ValueError("Invalid 'enabled' field type")
        if not isinstance(timeout, int) or not (1 <= timeout <= 120):
            raise ValueError("Invalid 'timeout' field")
        
        normalized_name = name.strip()
        if normalized_name in seen_names:
            raise ValueError("Duplicate service name")
        seen_names.add(normalized_name)
        
        services.append({
            "name": normalized_name,
            "host": host.strip(),
            "port": port,
            "enabled": enabled,
            "timeout": timeout,
        })
    
    # Sort services by normalized name
    services.sort(key=lambda x: x["name"])
    
    return {
        "version": config.get("version", 1),
        "services": services,
    }
