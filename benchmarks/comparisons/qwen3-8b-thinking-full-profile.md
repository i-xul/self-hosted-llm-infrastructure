# Qwen3 8B Thinking Mode Evaluation

Benchmark date: 2026-12-30.

## Environment

| Setting | Value |
|---|---|
| Model | Qwen3 8B Q4_K_M |
| Inference engine | Ollama 0.40.26 |
| GPU | AMD Radeon RX 7800 XT |
| Context length | 8192 |
| Generation limit | 2048 |
| Temperature | 0 |
| Seed | 42 |
| Repetitions per task and mode | 3 |
| Model retention | 0 |

## Methodology

Four reasoning tasks were evaluated in both thinking modes.
The comparison contains 24 executions, including two reused
results and 22 new local generations. Model identity, prompt
identity and separate workload profiles were verified.

## Thinking Resource Calibration

| Metric | Value |
|---|---:|
| Duration (s) | 88.544 |
| Resource samples | 34 |
| Active model samples | 17 |
| RAM increase (GiB) | 5.030 |
| VRAM increase (GiB) | 6.451 |
| Peak VRAM usage (GiB) | 8.877 |

The calibration completed successfully. Partial GPU counter
coverage was accounted for by the resource admission policy.

## Benchmark Results

| Task | Mode | Completed | Mean tokens | Mean duration (s) |
|---|---|---:|---:|---:|
| reasoning-constraints | off | 3/3 | 274.00 | 41.237 |
| reasoning-constraints | on | 3/3 | 482.00 | 39.603 |
| reasoning-logic | off | 3/3 | 382.00 | 41.668 |
| reasoning-logic | on | 0/3 | 2048.00 | 57.752 |
| reasoning | off | 3/3 | 283.00 | 40.360 |
| reasoning | on | 3/3 | 781.00 | 43.025 |
| reasoning-troubleshooting | off | 3/3 | 176.00 | 39.573 |
| reasoning-troubleshooting | on | 0/3 | 2048.00 | 58.069 |
| ALL | off | 12/12 | 278.75 | 40.709 |
| ALL | on | 6/12 | 1339.75 | 49.612 |

## Observations

Thinking-disabled execution completed all 12 answers.

Thinking-enabled execution completed 6 of 12 answers.
All three scheduling runs and all three troubleshooting runs
reached the configured generation limit.

Thinking mode produced approximately 4.81 times as many tokens
and increased mean end-to-end duration by approximately 21.9%.

The previously reviewed constraint-evaluation answer correctly
selected Server D in both modes. The thinking-disabled answer
evaluated all four servers, while the thinking-enabled answer
omitted the required evaluation of the other three servers.

## Limitations

- Completion does not establish factual or technical correctness.
- The full set of final answers is available for manual review.
- End-to-end durations include model loading and admission overhead.
- The experiment used one model, one quantization and a small
  diagnostic task set.
- Different context and generation limits may change the results.
- Deterministic repetitions do not represent independent tasks.

## Recommendation

Keep thinking disabled by default for this model under the tested
configuration. Retain explicit thinking-mode evaluation in the
Full profile for supported models, using separately measured
resource profiles.

## Benchmark Data

[Reproducible comparison evidence](data/20261230-qwen3-8b-thinking/README.md)
