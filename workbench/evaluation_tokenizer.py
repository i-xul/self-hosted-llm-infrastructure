"""Identity-verified offline token counting for benchmark admission."""

import hashlib
import json
import re
import subprocess

from dataclasses import dataclass
from pathlib import Path


TOKEN_MARGIN = 256

SUPPORTED_MODELS = {
    "qwen3:8b",
    "llama3.1:8b",
}

EXPECTED_JOBS = {
    "prompt:finnish:r1:off",
    "prompt:python:r1:off",
    "prompt:reasoning:r1:off",
    "coding:service-config-validation:r1:off",
}


@dataclass(frozen=True)
class TokenizerQualification:
    report: Path
    executable: Path
    model_root: Path


def sha256_file(path):
    digest = hashlib.sha256()

    with Path(path).open("rb") as file:
        while chunk := file.read(8 * 1024 * 1024):
            digest.update(chunk)

    return digest.hexdigest()


def valid_digest(value):
    return (
        isinstance(value, str)
        and re.fullmatch(r"[0-9a-f]{64}", value) is not None
    )


def validate_qualification(report, model, identity):
    if model not in SUPPORTED_MODELS:
        raise ValueError("No qualified tokenizer template.")

    if (
        report.get("resource_gate_modified") is not False
        or report.get("local_model_generations") != 0
        or report.get("cloud_api_requests") != 0
    ):
        raise ValueError("Invalid tokenizer qualification report.")

    matches = [
        item for item in report["models"]
        if item["model"] == model
    ]

    if len(matches) != 1:
        raise ValueError("Missing or duplicate model qualification.")

    qualification = matches[0]

    if (
        qualification["model_identity"] != identity
        or qualification["historical_test_count"] != 4
        or qualification["exact_matches"] != 4
        or qualification["maximum_absolute_difference"] != 0
        or qualification["generation_authorized"] is not False
    ):
        raise ValueError("Tokenizer qualification mismatch.")

    rows = [
        row for row in report["historical_token_comparison"]
        if row["model"] == model
    ]

    if (
        len(rows) != 4
        or {row["job_id"] for row in rows} != EXPECTED_JOBS
    ):
        raise ValueError("Incomplete tokenizer comparison evidence.")

    for row in rows:
        measured = row["tokenizer_tokens"]
        actual = row["ollama_prompt_tokens"]

        if (
            type(measured) is not int
            or type(actual) is not int
            or measured <= 0
            or measured != actual
            or row["difference"] != 0
            or row["absolute_difference"] != 0
            or row["exact_match"] is not True
        ):
            raise ValueError("Invalid historical token comparison.")

    if not valid_digest(report["tokenizer_sha256"]):
        raise ValueError("Invalid tokenizer executable digest.")

    if not valid_digest(qualification["gguf_sha256"]):
        raise ValueError("Invalid qualified GGUF digest.")

    return qualification


def render_prompt(model, prompt):
    if model == "qwen3:8b":
        return (
            "<|im_start|>user\n"
            + prompt
            + " /no_think<|im_end|>\n"
            + "<|im_start|>assistant\n"
            + "<think>\n\n</think>\n\n"
        )

    if model == "llama3.1:8b":
        return (
            "<|start_header_id|>user<|end_header_id|>\n\n"
            + prompt
            + "<|eot_id|>"
            + "<|start_header_id|>assistant<|end_header_id|>\n\n"
        )

    raise ValueError("Unsupported tokenizer template.")


def resolve_verified_blob(model_root, model, identity, expected):
    name, tag = model.split(":", 1)

    manifest_path = (
        Path(model_root)
        / "manifests"
        / "registry.ollama.ai"
        / "library"
        / name
        / tag
    )

    manifest_digest = sha256_file(manifest_path)

    if manifest_digest != identity["digest"].removeprefix(
        "sha256:"
    ).lower():
        raise ValueError("Model manifest identity changed.")

    manifest = json.loads(
        manifest_path.read_text(encoding="utf-8")
    )

    layers = [
        item for item in manifest["layers"]
        if item["mediaType"]
        == "application/vnd.ollama.image.model"
    ]

    if len(layers) != 1:
        raise ValueError("Unexpected model layer count.")

    if any(
        item["mediaType"] == "application/vnd.ollama.image.system"
        for item in manifest["layers"]
    ):
        raise ValueError("Unqualified separate system prompt.")

    layer = layers[0]

    if layer["digest"] != "sha256:" + expected:
        raise ValueError("Qualified GGUF layer changed.")

    blob = Path(model_root) / "blobs" / (
        layer["digest"].replace(":", "-")
    )

    if blob.stat().st_size != layer["size"]:
        raise ValueError("Model layer size changed.")

    with blob.open("rb") as file:
        if file.read(4) != b"GGUF":
            raise ValueError("Invalid GGUF model.")

    if sha256_file(blob) != expected:
        raise ValueError("GGUF integrity check failed.")

    return blob


def count_tokens(executable, blob, prompt):
    process = subprocess.run(
        [
            str(executable),
            "--offline",
            "-m", str(blob),
            "--stdin",
            "--ids",
        ],
        input=prompt.encode("utf-8"),
        capture_output=True,
        timeout=120,
        check=False,
    )

    if process.returncode != 0:
        raise RuntimeError(
            "Offline tokenizer failed: "
            + process.stderr.decode(
                "utf-8", errors="replace"
            )[-2000:]
        )

    output = process.stdout.decode("utf-8")

    try:
        ids = json.loads(output.strip())

    except json.JSONDecodeError:
        matches = re.findall(
            r"\[\s*\d+(?:\s*,\s*\d+)*\s*\]",
            output,
        )

        if len(matches) != 1:
            raise ValueError("Unexpected tokenizer output.")

        ids = json.loads(matches[0])

    if (
        not isinstance(ids, list)
        or not ids
        or any(type(token) is not int or token < 0 for token in ids)
    ):
        raise ValueError("Invalid tokenizer token IDs.")

    return len(ids)


def measure_token_input(qualification, model, profile, prompt):
    """Measure an input using verified local tokenizer evidence."""

    if profile["model"] != model:
        raise ValueError("Tokenizer profile model mismatch.")

    report_bytes = Path(qualification.report).read_bytes()

    report = json.loads(report_bytes)

    identity = profile["model_identity"]

    verified = validate_qualification(
        report, model, identity
    )

    executable = Path(qualification.executable).resolve()

    if sha256_file(executable) != report["tokenizer_sha256"]:
        raise ValueError("Tokenizer executable changed.")

    blob = resolve_verified_blob(
        qualification.model_root,
        model,
        identity,
        verified["gguf_sha256"],
    )

    rendered = render_prompt(model, prompt)

    tokens = count_tokens(
        executable, blob, rendered
    )

    return {
        "method": "qualified_offline_tokenizer",
        "tokens": tokens,
        "margin": TOKEN_MARGIN,
        "input_bound": tokens + TOKEN_MARGIN,
        "prompt_sha256": hashlib.sha256(
            prompt.encode("utf-8")
        ).hexdigest(),
        "qualification_sha256": hashlib.sha256(
            report_bytes
        ).hexdigest(),
        "tokenizer_sha256": report["tokenizer_sha256"],
        "gguf_sha256": verified["gguf_sha256"],
    }


def qualification_binding(qualification, model, identity):
    """Pin verified tokenizer evidence for checkpoint execution."""
    report_bytes = Path(qualification.report).read_bytes()
    report = json.loads(report_bytes)

    verified = validate_qualification(report, model, identity)

    executable_digest = sha256_file(qualification.executable)

    if executable_digest != report["tokenizer_sha256"]:
        raise ValueError("Tokenizer executable changed.")

    if not Path(qualification.model_root).is_dir():
        raise ValueError("Tokenizer model directory not found.")

    return {
        "qualification_sha256": hashlib.sha256(
            report_bytes
        ).hexdigest(),
        "tokenizer_sha256": executable_digest,
        "gguf_sha256": verified["gguf_sha256"],
    }
