"""Shared Qwen3 ChatML formatting for controlled benchmarks."""


def build_qwen3_chatml_prompt(
    prompt: str,
    *,
    think_enabled: bool = False,
) -> str:
    """Build a deterministic single-turn Qwen3 ChatML prompt."""
    if not isinstance(prompt, str):
        raise TypeError("Prompt must be a string.")

    if not isinstance(think_enabled, bool):
        raise TypeError("think_enabled must be a boolean.")

    if not prompt.strip():
        raise ValueError("Prompt must not be empty.")

    reserved_tokens = (
        "<|im_start|>",
        "<|im_end|>",
    )

    if any(token in prompt for token in reserved_tokens):
        raise ValueError("Prompt contains reserved ChatML tokens.")

    result = (
        "<|im_start|>user\n"
        + prompt
        + "<|im_end|>\n"
        + "<|im_start|>assistant\n"
    )

    if not think_enabled:
        result += "<think>\n\n</think>\n\n"

    return result
