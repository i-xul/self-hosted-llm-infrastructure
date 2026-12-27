"""Bounded adaptive generation for local language models."""

import time


BUDGETS = (
    (8192, 2048),
    (12288, 4096),
)


def generate_with_budget(
    model,
    prompt,
    *,
    generate,
    record_response=None,
):
    """Retry explicit generation-limit failures at most once."""

    attempts = []

    for index, (num_ctx, num_predict) in enumerate(
        BUDGETS, start=1
    ):
        print(
            f"Budget attempt {index}/{len(BUDGETS)}: "
            f"{model}, context={num_ctx}, "
            f"generation={num_predict}",
            flush=True,
        )

        started = time.perf_counter()

        response = generate(
            model,
            prompt,
            num_ctx=num_ctx,
            num_predict=num_predict,
        )

        duration = time.perf_counter() - started

        if record_response is not None:
            record_response(index, response)

        attempts.append({
            "budget_attempt": index,
            "model": model,
            "num_ctx": num_ctx,
            "num_predict": num_predict,
            "generated_tokens": response.get("eval_count"),
            "prompt_tokens": response.get("prompt_eval_count"),
            "done": response.get("done"),
            "done_reason": response.get("done_reason"),
            "duration_seconds": round(duration, 3),
        })

        if not (
            response.get("done") is True
            and response.get("done_reason") == "length"
        ):
            return response, attempts

        if index < len(BUDGETS):
            print(
                "Generation limit reached; increasing budget.",
                flush=True,
            )

    return response, attempts
