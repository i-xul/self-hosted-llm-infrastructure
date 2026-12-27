import json

def parse_service_config(text):
    """Parse a service configuration."""
    
    try:
        config = json.loads(text)
    except json.JSONDecodeError:
        raise ValueError("Invalid JSON input")
    
    if not isinstance(config, dict):
        raise ValueError("Invalid JSON root")
    
    if "version" not in config:
        raise ValueError("Missing 'version' field")
    
    if not isinstance(config["version"], int) or config["version"] != 1:
        raise ValueError("Unsupported version")
    
    if "services" not in config:
        raise ValueError("Missing 'services' field")
    
    if not isinstance(config["services"], list):
        raise ValueError("Invalid 'services' field")
    
    services = []
    
    for service in config["services"]:
        if not isinstance(service, dict):
            raise ValueError("Invalid service object")
        
        name = service["name"].strip()
        host = service["host"].strip()
        
        if not name or not host:
            raise ValueError("Missing 'name' or 'host' field")
        
        if not isinstance(service["port"], int) or service["port"] < 1 or service["port"] > 65535:
            raise ValueError("Invalid 'port' field")
        
        enabled = service.get("enabled", True)
        if not isinstance(enabled, bool):
            raise ValueError("Invalid 'enabled' field")
        
        timeout = service.get("timeout", 10)
        if not isinstance(timeout, int) or timeout < 1 or timeout > 120:
            raise ValueError("Invalid 'timeout' field")
        
        if any(key in service for key in ["enabled", "timeout"]):
            if service["enabled"] != enabled or service["timeout"] != timeout:
                raise ValueError("Invalid 'enabled' or 'timeout' field")
        
        services.append({
            "name": name,
            "host": host,
            "port": service["port"],
            "enabled": enabled,
            "timeout": timeout,
        })
    
    if len(services) != len(set(service["name"] for service in services)):
        raise ValueError("Duplicate service names")
    
    services.sort(key=lambda x: x["name"])
    
    return {
        "version": config["version"],
        "services": services,
    }
