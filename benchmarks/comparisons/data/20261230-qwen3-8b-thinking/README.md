
# Qwen3 8B Thinking Comparison Data

Benchmark date: 2026-12-30.

This dataset contains 24 local reasoning benchmark executions:
12 thinking-disabled and 12 thinking-enabled executions.

Two previously verified results were reused. The remaining
22 executions were generated during the comparison experiment.

## Files

- `configuration.json`: Model identity, workload bindings and settings.
- `runs.csv`: Individual execution metrics.
- `summary.csv`: Aggregated execution metrics.
- `summary.json`: Machine-readable aggregate results.
- `quality-review.txt`: Benchmark prompts and distinct final answers.

Completed generations and correct answers are separate concepts.
The answer review is preserved for subsequent qualitative evaluation.

No cloud inference or generated code execution was performed.
