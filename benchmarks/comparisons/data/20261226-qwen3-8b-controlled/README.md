# Controlled Qwen3 8B Benchmark Dataset

Benchmark date: 2026-12-26.

## Contents

- runs.csv: sanitized metrics for all 112 benchmark executions.
- comparison.csv: non-thinking performance by prompt.
- resource-summary.csv: aggregate memory measurements.
- token-summary.csv: aggregate token measurements.
- resource-prompt-comparison.csv: resource usage by prompt.
- thinking-comparison.csv: thinking-mode performance.
- reasoning-quality-review.txt: distinct non-thinking responses.
- thinking-quality-review.txt: completed thinking-enabled
  responses and incomplete-run status information.

The measured dataset contains 60 non-thinking and 24
thinking-enabled warm runs.

Warm-up executions are retained in runs.csv but excluded
from measured performance statistics.

Missing resource measurements are represented by empty fields.

Raw thinking traces, server logs and local filesystem paths
are not included in the published dataset.

See the [comparison report](../../ollama-vs-llama.cpp-qwen3-8b.md).
