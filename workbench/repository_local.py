"""Local generation and review-gated repository model routing."""

import ast
import json
import time
import urllib.request
from pathlib import Path

from workbench.repository_candidate import (
    python_ast_equivalent,
    recover_python_candidate,
)
from workbench.repository_external import sha256
from workbench.repository_acceptance import validate_candidate_path
from workbench.routed_loop import generate_local
from workbench.generation_budget import generate_with_budget


def require(condition, message):
    if not condition:
        raise ValueError(message)


def save(path, data):
    with Path(path).open("x", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)
        file.write("\n")


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def api_get(path):
    with urllib.request.urlopen(
        "http://127.0.0.1:11434" + path,
        timeout=30,
    ) as response:
        return json.load(response)


def verify_local_models(models, expected):
    installed = {
        row["name"]: row
        for row in api_get("/api/tags")["models"]
    }

    selected = {}

    for model in models:
        require(model in expected, f"Unapproved model: {model}")
        require(model in installed, f"Model not installed: {model}")

        item = installed[model]

        require(
            item["digest"] == expected[model],
            f"Model identity changed: {model}",
        )

        require(
            item.get("size", 0) > 0
            and not item.get("remote_host")
            and not item.get("remote_model"),
            f"Model is not verified as local: {model}",
        )

        selected[model] = item["digest"]

    return selected


def make_prompt(context, test_class, methods, previous=None):
    pieces = [
        "Create one complete Python unittest module.",
        "Use only the supplied repository context.",
        "Do not modify production source code.",
        "Return the complete Python module without explanations.",
        "Required class: " + test_class,
        "Required test methods: " + ", ".join(methods),
        "",
        "TASK:",
        context["task"],
        "",
    ]

    for item in context["files"]:
        pieces.extend([
            "REPOSITORY FILE: " + item["path"],
            item["content"],
            "",
        ])

    if previous:
        pieces.extend([
            "PREVIOUS FAILED CANDIDATE:",
            previous["source"].decode("utf-8"),
            "",
            "PREVIOUS ACCEPTANCE FEEDBACK:",
            previous["feedback"],
            "",
            "Correct the candidate without removing required tests.",
        ])

    return "\n".join(pieces)


def load_previous(receipt_dir, acceptance_dir, context, candidate_path):
    receipt_dir = Path(receipt_dir)
    acceptance_dir = Path(acceptance_dir)

    metadata = load(receipt_dir / "receiver-result.json")
    source = (receipt_dir / "candidate.py").read_bytes()
    evaluation = load(acceptance_dir / "acceptance-result.json")

    require(
        evaluation["accepted"] is False,
        "Previous candidate has not failed acceptance.",
    )

    require(
        sha256(source)
        == metadata["candidate_sha256"]
        == evaluation["candidate_sha256"],
        "Previous candidate integrity mismatch.",
    )

    for key in ("repository", "revision"):
        require(
            metadata[key] == evaluation[key] == context[key],
            "Previous repository identity mismatch.",
        )

    require(
        evaluation["candidate_path"] == candidate_path,
        "Previous candidate path mismatch.",
    )

    result = load(acceptance_dir / "docker-result.json")

    feedback = (
        result["stdout"] + "\n" + result["stderr"]
    )[-6000:]

    return {
        "source": source,
        "sha256": sha256(source),
        "feedback": feedback,
    }


def run_local_generation(
    *,
    context_bytes,
    candidate_path,
    test_class,
    expected_methods,
    models,
    model_digests,
    output_dir,
    previous=None,
    generate=None,
    adaptive_budget=False,
):
    context = json.loads(context_bytes.decode("utf-8"))

    validate_candidate_path(candidate_path)

    methods = tuple(expected_methods)
    models = tuple(models)

    require(
        methods
        and len(methods) == len(set(methods))
        and all(
            name.isidentifier() and name.startswith("test_")
            for name in methods
        ),
        "Invalid expected test methods.",
    )

    require(
        test_class.isidentifier(),
        "Invalid test class.",
    )

    require(
        models
        and len(models) == len(set(models))
        and all(model in model_digests for model in models),
        "Invalid model routing plan.",
    )

    for item in context["files"]:
        require(
            sha256(item["content"].encode("utf-8"))
            == item["sha256"],
            "Context source integrity mismatch.",
        )

    output = Path(output_dir)
    output.mkdir(exist_ok=False)

    prompt = make_prompt(
        context,
        test_class,
        methods,
        previous,
    )

    (output / "prompt.txt").write_text(
        prompt,
        encoding="utf-8",
    )

    attempts = []
    chosen = None

    if generate is None:
        generate = generate_local

    for index, model in enumerate(models, start=1):
        directory = output / f"attempt-{index}"
        directory.mkdir()

        print(f"Generating with {model}", flush=True)

        started = time.perf_counter()
        budget_attempts = []

        if adaptive_budget:
            response, budget_attempts = generate_with_budget(
                model,
                prompt,
                generate=generate,
                record_response=lambda index, raw: save(
                    directory / f"budget-{index}-response.json",
                    raw,
                ),
            )
        else:
            response = generate(model, prompt)
        duration = time.perf_counter() - started

        save(directory / "response.json", response)

        record = {
            "attempt": index,
            "model": model,
            "model_digest": model_digests[model],
            "duration_seconds": round(duration, 3),
            "generated_tokens": response.get("eval_count"),
            "done_reason": response.get("done_reason"),
            "candidate_executed": False,
        }

        if adaptive_budget:
            record["generation_budget_attempts"] = budget_attempts

        try:
            require(
                response.get("done") is True
                and response.get("done_reason") == "stop",
                "Incomplete model response.",
            )

            recovered = recover_python_candidate(
                response.get("response"),
                expected_methods=methods,
                previous_sha256=(
                    previous["sha256"]
                    if previous else None
                ),
            )

            source = recovered["source"].encode("utf-8")

            if previous:
                require(
                    sha256(previous["source"]) == previous["sha256"],
                    "Previous candidate integrity mismatch.",
                )

                equivalent = python_ast_equivalent(
                    previous["source"],
                    source,
                )

                record["recovered_candidate_sha256"] = sha256(source)
                record["ast_changed"] = not equivalent

                require(
                    not equivalent,
                    "Recovered candidate AST is unchanged.",
                )

            tree = ast.parse(recovered["source"])

            classes = [
                node for node in tree.body
                if isinstance(node, ast.ClassDef)
                and node.name == test_class
            ]

            require(
                len(classes) == 1,
                "Expected test class not found.",
            )

            class_methods = {
                node.name
                for node in classes[0].body
                if isinstance(node, ast.FunctionDef)
                and node.name.startswith("test_")
            }

            require(
                class_methods == set(methods),
                "Required methods are not in expected class.",
            )

        except (ValueError, SyntaxError) as error:
            record["status"] = "invalid_candidate"
            record["error"] = str(error)

            attempts.append(record)
            save(directory / "result.json", record)

            print("Invalid candidate; trying next model.", flush=True)
            continue

        record["status"] = "review_required"
        record["candidate_sha256"] = sha256(source)
        record["recovery_mode"] = recovered["recovery_mode"]

        attempts.append(record)
        save(directory / "result.json", record)

        receipt = {
            "provider": model,
            "repository": context["repository"],
            "revision": context["revision"],
            "status": "review_required",
            "repair_scope": "new_test_module",
            "candidate_path": candidate_path,
            "candidate_sha256": sha256(source),
            "parent_candidate_sha256": (
                previous["sha256"]
                if previous else None
            ),
            "context_sha256": sha256(context_bytes),
            "protected_source_unchanged": True,
            "candidate_executed": False,
            "manual_approval_required": True,
            "automatic_merge_authorized": False,
            "automated_cloud_requests": 0,
        }

        with (output / "candidate.py").open("xb") as file:
            file.write(source)

        save(output / "receiver-result.json", receipt)

        module = Path(candidate_path).stem

        expected_tests = [
            f"{name} ({module}.{test_class}.{name})"
            for name in methods
        ]

        save(output / "expected-tests.json", expected_tests)

        chosen = model
        break

    summary = {
        "repository": context["repository"],
        "revision": context["revision"],
        "context_sha256": sha256(context_bytes),
        "status": (
            "review_required"
            if chosen else "local_attempts_exhausted"
        ),
        "selected_model": chosen,
        "attempt_count": len(attempts),
        "model_switches": max(0, len(attempts) - 1),
        "attempts": attempts,
        "candidate_executed": False,
        "automatic_merge_authorized": False,
        "automated_cloud_requests": 0,
    }

    save(output / "local-summary.json", summary)

    return summary


from workbench.resource_admission import (
    generate_guarded_profile_local,
    select_admitted_models,
)

from workbench.repository_model_profiles import (
    ROUTING_PROFILES,
    select_models,
)


def local_command(args):
    profile = getattr(args, "routing_profile", None)
    models = select_models(profile, args.model)
    if profile is not None:
        models = select_admitted_models(models)

    context_bytes = Path(args.context).read_bytes()

    require(
        sha256(context_bytes) == args.context_sha256,
        "Context file identity mismatch.",
    )

    context = json.loads(context_bytes.decode("utf-8"))

    require(
        bool(args.previous_receipt)
        == bool(args.previous_acceptance),
        "Both previous repair inputs are required.",
    )

    require(
        not Path(args.output).exists(),
        "Output directory already exists.",
    )

    plan = load(args.models_manifest)

    digests = verify_local_models(
        models,
        plan["models"],
    )

    previous = None

    if args.previous_receipt:
        previous = load_previous(
            args.previous_receipt,
            args.previous_acceptance,
            context,
            args.candidate_path,
        )

    result = run_local_generation(
        context_bytes=context_bytes,
        candidate_path=args.candidate_path,
        test_class=args.test_class,
        expected_methods=args.expected_method,
        models=models,
        model_digests=digests,
        output_dir=args.output,
        previous=previous,
        adaptive_budget=bool(profile) or getattr(args, "adaptive_budget", False),
        **({"generate": generate_guarded_profile_local} if profile else {}),
    )

    verify_local_models(models, digests)

    print(json.dumps(result, indent=2))

    return 0


def add_local_command(commands):
    parser = commands.add_parser(
        "local",
        help="Generate local candidates with review-gated routing.",
    )

    for name in (
        "context",
        "context-sha256",
        "candidate-path",
        "test-class",
        "models-manifest",
        "output",
    ):
        parser.add_argument("--" + name, required=True)

    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--model", action="append")
    selection.add_argument(
        "--routing-profile",
        choices=tuple(ROUTING_PROFILES),
        help="Benchmark-informed local model selection.",
    )

    parser.add_argument(
        "--expected-method",
        action="append",
        required=True,
    )

    parser.add_argument("--previous-receipt")
    parser.add_argument("--previous-acceptance")

    parser.add_argument(
        "--adaptive-budget",
        action="store_true",
        help="Retry truncated responses with a larger generation budget.",
    )

    parser.set_defaults(handler=local_command)
