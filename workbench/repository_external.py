"""Receive manually supplied single-method external repairs."""

import ast
import hashlib
import re
import textwrap


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_hash(data, expected, label):
    require(
        isinstance(expected, str)
        and re.fullmatch(r"[a-f0-9]{64}", expected) is not None,
        f"Invalid expected {label} hash.",
    )

    require(
        sha256(data) == expected,
        f"{label} integrity mismatch.",
    )


def parse_response(response):
    require(
        isinstance(response, bytes)
        and 0 < len(response) <= 65536,
        "Invalid external response size.",
    )

    source = response.decode("utf-8")
    source = source.replace("\r\n", "\n").strip("\n")

    require("\r" not in source, "Unsupported newline format.")

    fence = chr(96) * 3
    lines = source.split("\n")

    if lines[0].strip() in (fence, fence + "python"):
        require(
            len(lines) >= 3
            and lines[-1].strip() == fence,
            "Incomplete response code fence.",
        )

        source = "\n".join(lines[1:-1])

    source = textwrap.dedent(source).strip("\n")

    tree = ast.parse(source)

    require(
        len(tree.body) == 1
        and isinstance(tree.body[0], ast.FunctionDef),
        "Response must contain exactly one method.",
    )

    method = tree.body[0]

    require(
        not method.decorator_list,
        "Method decorators are not permitted.",
    )

    compile(source, "<external-response>", "exec")

    return source, method


def split_method(source, target):
    tree = ast.parse(source)

    matches = [
        node
        for parent in tree.body
        if isinstance(parent, ast.ClassDef)
        for node in parent.body
        if isinstance(node, ast.FunctionDef)
        and node.name == target
    ]

    require(
        len(matches) == 1
        and not matches[0].decorator_list,
        "Expected exactly one undecorated target method.",
    )

    method = matches[0]
    lines = source.splitlines(keepends=True)

    prefix = "".join(lines[:method.lineno - 1])
    body = "".join(lines[method.lineno - 1:method.end_lineno])
    suffix = "".join(lines[method.end_lineno:])

    return prefix, body, suffix, method


def signature(method):
    return (
        ast.dump(method.args),
        ast.dump(method.returns) if method.returns else None,
        getattr(method, "type_comment", None),
        tuple(
            ast.dump(item)
            for item in getattr(method, "type_params", [])
        ),
    )


def receive_external_repair(
    *,
    package,
    manifest,
    parent_source,
    response,
    expected_package_sha256,
    expected_parent_sha256,
    expected_response_sha256,
    provider,
):
    """Prepare a repair for review without executing its code."""

    require(
        isinstance(provider, str) and provider.strip(),
        "External provider name is required.",
    )

    require(
        manifest["status"] == "awaiting_external_repair",
        "Unexpected escalation status.",
    )

    require(
        manifest["repair_scope"] == "single_method",
        "Unsupported external repair scope.",
    )

    require(
        manifest["package_sha256"] == expected_package_sha256,
        "Unexpected package manifest identity.",
    )

    require(
        manifest["candidate_sha256"] == expected_parent_sha256,
        "Unexpected parent manifest identity.",
    )

    verify_hash(package, expected_package_sha256, "Package")
    verify_hash(parent_source, expected_parent_sha256, "Parent")
    verify_hash(response, expected_response_sha256, "Response")

    target = manifest["target_method"]

    require(
        isinstance(target, str)
        and target.isidentifier()
        and target.startswith("test_"),
        "Invalid target test method.",
    )

    original = parent_source.decode("utf-8")

    prefix, old_body, suffix, old_method = split_method(
        original, target
    )

    replacement, new_method = parse_response(response)

    require(
        new_method.name == target,
        "External response targets the wrong method.",
    )

    require(
        signature(new_method) == signature(old_method),
        "Target method signature changed.",
    )

    indent = re.match(r"[ \t]*", old_body).group()
    newline = "\r\n" if "\r\n" in old_body else "\n"

    replacement = textwrap.indent(
        replacement,
        indent,
    ).replace("\n", newline)

    if old_body.endswith("\n"):
        replacement += newline

    candidate = prefix + replacement + suffix

    compile(candidate, "<external-candidate>", "exec")

    new_prefix, _, new_suffix, _ = split_method(
        candidate, target
    )

    require(
        new_prefix == prefix
        and new_suffix == suffix,
        "Protected source changed.",
    )

    candidate_bytes = candidate.encode("utf-8")
    candidate_hash = sha256(candidate_bytes)

    require(
        candidate_hash != expected_parent_sha256,
        "External response did not change candidate.",
    )

    return {
        "source": candidate_bytes,
        "metadata": {
            "provider": provider,
            "repository": manifest["repository"],
            "revision": manifest["revision"],
            "status": "review_required",
            "repair_scope": "single_method",
            "target_method": target,
            "package_sha256": expected_package_sha256,
            "parent_candidate_sha256": expected_parent_sha256,
            "external_response_sha256": expected_response_sha256,
            "candidate_sha256": candidate_hash,
            "protected_source_unchanged": True,
            "candidate_executed": False,
            "manual_approval_required": True,
            "automatic_merge_authorized": False,
            "automated_cloud_requests": 0,
        },
    }
