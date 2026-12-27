# Multi-File Service Health Report

Repair both Python modules of a small homelab monitoring application.

Use only the Python standard library.

Preserve the filenames and public function signatures.

## Module 1: policy.py

Implement `parse_policy(text)`.

Requirements:

- Input must be a string containing JSON.
- The root must be an object containing exactly one key: services.
- services must be a list of strings.
- Each service name must be trimmed and non-empty.
- Duplicate names after trimming are invalid.
- Names are case-sensitive.
- Return the normalized names in ascending Python string order.
- An empty service list is allowed.
- Invalid input must raise ValueError.

## Module 2: health_report.py

Implement `build_health_report(policy_text, observations)`.

Import the policy module using `import policy`.

Call `policy.parse_policy(policy_text)` exactly once and use its
returned service list. Do not duplicate policy parsing.

Observations must be a list. Otherwise raise ValueError.

Each valid observation is a dictionary containing:

- name: a non-empty string after trimming
- status: exactly "up" or "down"
- timestamp: a non-negative integer, excluding boolean values

Ignore malformed observations and observations for unconfigured services.
Additional observation fields are allowed and ignored.

For each configured service, select the observation with the greatest
timestamp. If timestamps are equal, the later valid input wins.

A service without a valid observation has status "unknown"
and timestamp None.

Return exactly this structure:

{
    "services": [
        {"name": "example", "status": "up", "timestamp": 10}
    ],
    "counts": {
        "up": 1,
        "down": 0,
        "unknown": 0
    }
}

Services must appear in ascending name order.

All three count keys must always be present.

Do not modify the input observations or their dictionaries.

Do not access files, networks, external processes or environment variables.

Both modules must remain independently importable.
