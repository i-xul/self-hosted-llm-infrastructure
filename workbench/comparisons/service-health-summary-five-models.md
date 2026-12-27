# Five-Model Coding and Self-Repair Comparison

Benchmark dates: 2026-12-26 and 2026-12-27

## Objective

Extend the original four-model coding benchmark with the
coding-specialized Qwen2.5-Coder 14B model.

## Environment

- Windows 11
- AMD Radeon RX 7800 XT, 16 GiB VRAM
- Ollama 0.40.26
- Docker Engine 29.7.2
- Temperature: 0
- Seed: 42
- Context: 4096 tokens
- Requested generation limit: 1024 tokens
- One initial generation and one self-repair attempt per model

The original task, starter code, acceptance tests and
evaluation methodology were preserved.

## Acceptance Results

| Model | Before | After | Fixed | Regressions | Final quality | Accepted |
|---|---:|---:|---:|---:|---:|---|
| qwen3:8b | 5/6 | 6/6 | 1 | 0 | 100.00% | Yes |
| llama3.1:8b | 5/6 | 5/6 | 0 | 0 | 83.33% | No |
| gemma3:12b | 5/6 | 5/6 | 0 | 0 | 83.33% | No |
| phi4:14b | 5/6 | 5/6 | 1 | 1 | 83.33% | No |
| qwen2.5-coder:14b | 5/6 | 5/6 | 0 | 0 | 83.33% | No |

## Generation Performance

| Model | Initial tokens | Initial tok/s | Repair tokens | Repair tok/s |
|---|---:|---:|---:|---:|
| qwen3:8b | 214 | 89.49 | 204 | 87.92 |
| llama3.1:8b | 165 | 96.73 | 182 | 95.47 |
| gemma3:12b | 209 | 58.45 | 209 | 56.71 |
| phi4:14b | 200 | 56.09 | 189 | 55.63 |
| qwen2.5-coder:14b | 153 | 54.35 | 162 | 52.23 |

## Qwen2.5-Coder 14B Observations

The model used Q4_K_M quantization and 100 percent GPU
allocation. Ollama reported approximately 8.82 GiB of
model memory allocation during the initial run.

The initial candidate failed invalid-record validation.
The repair handled None records but still failed when
processing a string record. The original error therefore
remained unresolved at the acceptance-test level.

The repair introduced no additional failed acceptance tests.

Initial generation speed was 54.35 tokens per second.
Repair generation speed was 52.23 tokens per second.

The two model-loading measurements were 159.263 and
66.542 seconds. These individual measurements should
not be interpreted as a stable cold-start estimate.

## Conclusions

- Five models and ten generated candidates were evaluated.
- Sixty individual acceptance test executions were completed.
- Qwen3 8B was the only fully accepted model after self-repair.
- Qwen2.5-Coder 14B did not outperform Qwen3 8B on this task.
- All 66 workbench regression tests passed.

This experiment demonstrates the importance of complete
requirements validation rather than repairing only the
first exception reported by a failing test.

## Limitations

This comparison covers one small Python task and only one
self-repair opportunity per model.

The results do not establish a general coding model ranking.
Larger tasks, multi-file changes and repository-level
development require separate evaluation.

GPU allocation is not equivalent to peak system VRAM usage.

## Reproducibility

- [Original four-model report](service-health-summary-four-models.md)
- [Original dataset](data/20261226-service-health-summary/)
- [Qwen2.5-Coder dataset](data/20261227-qwen25-coder-14b/)
- [Task requirements](../tasks/service-health-summary/task.md)
- [Acceptance tests](../tasks/service-health-summary/test_acceptance.py)

The original four-model dataset remains unchanged.
Generated candidates are benchmark artifacts rather than
production implementations.

## Next Steps

Evaluate more demanding programming tasks, multi-file changes,
repository context handling and controlled local model selection.
