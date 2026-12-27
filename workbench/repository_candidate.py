"""Recover complete Python modules from local model responses."""

import ast
import hashlib
import re


def recover_python_candidate(
    response,
    *,
    expected_methods,
    previous_sha256=None,
    max_bytes=65536,
):
    """Recover a unique complete module without repairing its code."""

    if not isinstance(response, str):
        raise ValueError("Invalid response type.")

    if len(response.encode("utf-8")) > max_bytes:
        raise ValueError("Response exceeds size limit.")

    expected = set(expected_methods)

    if not expected:
        raise ValueError("Expected test methods are required.")

    possible = [("plain", response)]

    pattern = (
        r"^[ \t]*```(?:python|py)?[ \t]*\r?\n"
        r"(.*?)"
        r"^[ \t]*```[ \t]*(?:\r?\n|$)"
    )

    for match in re.finditer(
        pattern,
        response,
        flags=re.MULTILINE | re.DOTALL | re.IGNORECASE,
    ):
        possible.append(("fenced", match.group(1)))

    valid = {}
    errors = []

    for mode, source in possible:
        source = source.strip()

        if not source:
            continue

        source += "\n"

        try:
            tree = ast.parse(source)

            compile(tree, "candidate.py", "exec")

            methods = [
                node.name
                for parent in tree.body
                if isinstance(parent, ast.ClassDef)
                for node in parent.body
                if isinstance(node, ast.FunctionDef)
                and node.name.startswith("test_")
            ]

            if (
                len(methods) != len(expected)
                or set(methods) != expected
            ):
                raise ValueError(
                    "Expected test methods not preserved."
                )

            content = source.encode("utf-8")
            digest = hashlib.sha256(content).hexdigest()

            valid.setdefault(digest, {
                "source": source,
                "sha256": digest,
                "recovery_mode": mode,
                "test_methods": methods,
            })

        except (ValueError, SyntaxError) as error:
            errors.append(str(error))

    if not valid:
        raise ValueError(
            "No complete valid Python module: "
            + "; ".join(errors)
        )

    if len(valid) != 1:
        raise ValueError("Ambiguous complete Python modules.")

    result = next(iter(valid.values()))

    if result["sha256"] == previous_sha256:
        raise ValueError("Recovered candidate is unchanged.")

    return result


def python_ast_equivalent(before, after):
    """Compare Python syntax trees without source locations."""

    before_tree = ast.parse(before, type_comments=True)
    after_tree = ast.parse(after, type_comments=True)

    return (
        ast.dump(before_tree, include_attributes=False)
        == ast.dump(after_tree, include_attributes=False)
    )
