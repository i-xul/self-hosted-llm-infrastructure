# Task: Service Health Summary

## Objective

Repair the Python function summarize_checks(records).

The function processes service health check records and
returns a summary of the latest valid service states.

## Input

The input is a list of records.

A valid record is a dictionary containing:

- service: a non-empty string.
- status: either "up" or "down".

Leading and trailing whitespace must be removed from
service names.

Service names are case-sensitive.

Status values must match "up" or "down" exactly.

Invalid records must be ignored.

When a service occurs multiple times, the latest valid
record determines its current status.

An invalid later record must not overwrite an earlier
valid record.

The input must not be modified.

## Output

Return a dictionary containing:

- total: number of distinct valid services.
- healthy: number of services with status "up".
- unhealthy: number of services with status "down".
- unhealthy_services: alphabetically sorted service names
  whose latest valid status is "down".

## Constraints

- Use only the Python standard library.
- Preserve the function name and signature.
- Do not perform network or filesystem operations.
- Return the complete corrected Python implementation.
