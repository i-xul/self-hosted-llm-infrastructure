"""Local coding generation, evaluation and repair orchestration."""

from __future__ import annotations

import ast
import hashlib
import json
import re
import time
import urllib.request

from pathlib import Path


def save_json(path, data):
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def initial_prompt(task, starter):
    return (
        "You are a Python software developer.\n\n"
        "Repair the implementation according to the requirements.\n"
        "Return only the complete corrected Python source code.\n"
        "Do not include Markdown fences or explanations.\n\n"
        "REQUIREMENTS:\n"
        + task
        + "\n\nSTARTER CODE:\n"
        + starter
    )


def repair_prompt(task, candidate, evaluation):
    feedback = (
        f"Passed: {evaluation['passed']}\n"
        f"Failed: {evaluation['failed']}\n"
        f"Errors: {evaluation['errors']}\n\n"
        + evaluation["output"][-6000:]
    )

    return (
        "You are a Python software developer.\n"
        "Your previous implementation failed acceptance tests.\n"
        "Fix the defects without changing working behavior.\n"
        "Return only complete corrected Python source code.\n"
        "Do not include Markdown fences or explanations.\n\n"
        "ORIGINAL REQUIREMENTS:\n"
        + task
        + "\n\nYOUR PREVIOUS IMPLEMENTATION:\n"
        + candidate
        + "\n\nACCEPTANCE TEST FEEDBACK:\n"
        + feedback
    )


def extract_candidate(response):
    if response.get("done") is not True:
        raise ValueError("Incomplete model response.")

    if response.get("done_reason") != "stop":
        raise ValueError("Unexpected generation termination.")

    source = (response.get("response") or "").strip()

    fence = re.escape(chr(96) * 3)

    fenced = re.fullmatch(
        fence + r"(?:python|py)?\s*\n(.*?)\n" + fence,
        source,
        flags=re.DOTALL | re.IGNORECASE,
    )

    if fenced:
        source = fenced.group(1).strip()

    if not source:
        raise ValueError("Empty candidate.")

    candidate = (source.rstrip() + "\n").encode("utf-8")

    if len(candidate) > 65536:
        raise ValueError("Candidate exceeds size limit.")

    ast.parse(source)

    return candidate


def generate_ollama(
    prompt,
    attempt,
    *,
    model="qwen3:8b",
    supports_thinking=True,
):
    if not isinstance(model, str) or not model.strip():
        raise ValueError("Invalid model name.")

    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0,
            "seed": 42,
            "num_ctx": 4096,
            "num_predict": 1024,
        },
    }

    if supports_thinking:
        payload["think"] = False

    request = urllib.request.Request(
        "http://127.0.0.1:11434/api/generate",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    started = time.perf_counter()

    with urllib.request.urlopen(request, timeout=180) as response:
        raw = response.read(262145)

    if len(raw) > 262144:
        raise ValueError("Model response exceeds size limit.")

    result = json.loads(raw)

    result["client_duration_seconds"] = round(
        time.perf_counter() - started,
        3,
    )

    return result


def run_loop(
    *,
    task,
    starter,
    generate,
    evaluate,
    approved_hashes,
    output_dir,
    max_attempts=2,
):
    """Run a bounded coding loop with an explicit review gate."""

    if not 1 <= max_attempts <= 3:
        raise ValueError("Invalid attempt limit.")

    approved_hashes = frozenset(approved_hashes)

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=False)

    prompt = initial_prompt(task, starter)

    seen_hashes = set()
    history = []

    def finish(status):
        summary = {
            "status": status,
            "accepted": status == "accepted",
            "attempts": len(history),
            "total_generated_tokens": sum(
                entry.get("generated_tokens", 0)
                for entry in history
            ),
            "history": history,
        }

        save_json(output_dir / "summary.json", summary)
        return summary

    for attempt in range(1, max_attempts + 1):
        attempt_dir = output_dir / f"attempt-{attempt}"
        attempt_dir.mkdir()

        (attempt_dir / "prompt.txt").write_text(
            prompt,
            encoding="utf-8",
            newline="\n",
        )

        response = generate(prompt, attempt)

        save_json(
            attempt_dir / "response.json",
            response,
        )

        entry = {
            "attempt": attempt,
            "generated_tokens": response.get("eval_count") or 0,
            "executed": False,
        }

        history.append(entry)

        try:
            candidate = extract_candidate(response)
        except (ValueError, SyntaxError) as error:
            entry["error"] = str(error)
            return finish("invalid_candidate")

        digest = hashlib.sha256(candidate).hexdigest()

        entry["candidate_sha256"] = digest

        (attempt_dir / "candidate.py").write_bytes(candidate)

        if digest not in approved_hashes:
            entry["review_required"] = True
            return finish("review_required")

        if digest in seen_hashes:
            return finish("repeated_candidate")

        seen_hashes.add(digest)

        evaluation = evaluate(candidate, digest)

        entry["executed"] = True
        entry["passed"] = evaluation["passed"]
        entry["failed"] = evaluation["failed"]
        entry["errors"] = evaluation["errors"]
        entry["accepted"] = evaluation["accepted"]

        save_json(
            attempt_dir / "evaluation.json",
            evaluation,
        )

        if evaluation["accepted"]:
            return finish("accepted")

        if evaluation["errors"]:
            return finish("execution_error")

        prompt = repair_prompt(
            task,
            candidate.decode("utf-8"),
            evaluation,
        )

    return finish("attempt_limit_reached")
