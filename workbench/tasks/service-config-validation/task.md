# Task: Service Configuration Validation

## Objective

Repair the Python function parse_service_config(text).

The function must parse a JSON string containing service
configuration data and return a validated, normalized
Python dictionary.

## Input requirements

The input must be a string containing valid JSON.

The root must be a JSON object with the following fields:

- services: required list of service objects.
- version: optional integer, default 1.

Only version 1 is supported.
Unknown root fields must be rejected.
An empty services list is allowed.

Each service must contain:

- name: non-empty string.
- host: non-empty string.
- port: integer between 1 and 65535 inclusive.

Optional service fields:

- enabled: boolean, default true.
- timeout: integer between 1 and 120 inclusive, default 10.

Leading and trailing whitespace must be removed from
service names and hosts.

Service names must be unique after whitespace removal.
Service names are case-sensitive.

Unknown service fields must be rejected.

Boolean values must not be accepted as integers.

Floating-point numbers and numeric strings must not be
accepted as integers.

Duplicate JSON object keys must be rejected at every
object level.

## Output requirements

Return a dictionary with exactly these root fields:

- version
- services

Each output service must contain exactly:

- name
- host
- port
- enabled
- timeout

All optional fields must be present in the output.

Services must be sorted alphabetically by their
normalized, case-sensitive names using Python string
ordering.

Invalid input must raise ValueError.

## Constraints

- Use only the Python standard library.
- Do not read or write files.
- Do not access the network.
- Do not perform DNS lookups.
- Host validation requires only a non-empty string
  after whitespace removal.
- Return only the complete Python implementation.
