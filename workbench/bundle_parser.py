"""Strict multi-file response parsing with bounded format recovery."""

import re

REQUIRED_FILES = ("policy.py", "health_report.py")
MAX_RESPONSE_BYTES = 262144
MAX_SOURCE_BYTES = 65536


def parse_bundle(text):
    """Validate complete source blocks without executing them."""

    if not isinstance(text, str):
        raise ValueError("Response must be text.")

    if len(text.encode("utf-8")) > MAX_RESPONSE_BYTES:
        raise ValueError("Response exceeds size limit.")

    sources = {}
    current = None
    content = []

    for line in text.splitlines():
        if current is None:
            if not line.strip():
                continue

            match = re.fullmatch(
                r"<<<FILE:([a-z][a-z0-9_]*[.]py)>>>",
                line,
            )

            if not match:
                raise ValueError("Unexpected text outside source block.")

            current = match.group(1)

            if current not in REQUIRED_FILES or current in sources:
                raise ValueError("Unexpected or duplicate filename.")

            content = []

        elif line == "<<<END FILE>>>":
            source = "\n".join(content).rstrip() + "\n"

            if not source.strip():
                raise ValueError("Empty source.")

            compile(source, current, "exec", dont_inherit=True)
            sources[current] = source.encode("utf-8")
            current = None

        elif line.startswith("<<<"):
            raise ValueError("Unexpected nested file marker.")

        else:
            content.append(line)

    if current is not None or set(sources) != set(REQUIRED_FILES):
        raise ValueError("Missing or incomplete source blocks.")

    if sum(map(len, sources.values())) > MAX_SOURCE_BYTES:
        raise ValueError("Combined source size exceeds limit.")

    return sources


def recover_bundle(text):
    """Recover recognized outer wrappers without changing source blocks."""

    if not isinstance(text, str):
        raise ValueError("Response must be text.")

    if len(text.encode("utf-8")) > MAX_RESPONSE_BYTES:
        raise ValueError("Response exceeds size limit.")

    try:
        return parse_bundle(text), "strict"
    except (ValueError, SyntaxError):
        pass

    lines = text.splitlines()

    starts = [
        index for index, line in enumerate(lines)
        if line.startswith("<<<FILE:")
    ]

    ends = [
        index for index, line in enumerate(lines)
        if line == "<<<END FILE>>>"
    ]

    if not starts or not ends or starts[0] >= ends[-1]:
        raise ValueError("No complete recoverable source blocks.")

    first = starts[0]
    last = ends[-1]

    prefix = [
        line for line in lines[:first]
        if line.strip()
    ]

    suffix = [
        line for line in lines[last + 1:]
        if line.strip()
    ]

    changes = []

    if prefix:
        if prefix not in (["```python"], ["```"]):
            raise ValueError("Unrecognized response prefix.")

        if not suffix or suffix[0] != "```":
            raise ValueError("Missing closing Markdown fence.")

        suffix = suffix[1:]
        changes.append("outer_markdown_fence")

    if suffix:
        if len(suffix) != 1:
            raise ValueError("Unrecognized response suffix.")

        note = suffix[0]

        if (
            len(note) > 1024
            or "```" in note
            or "<<<" in note
            or ">>>" in note
            or not re.match(r"^Note(?::| that\b)", note)
        ):
            raise ValueError("Unrecognized trailing note.")

        changes.append("trailing_note")

    if not changes:
        raise ValueError("No recognized format correction.")

    candidate = "\n".join(lines[first:last + 1])

    sources = parse_bundle(candidate)

    return sources, "+".join(changes)
