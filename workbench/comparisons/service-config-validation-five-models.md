# Advanced Five-Model Coding and Self-Repair Comparison

Benchmark date: 2026-12-27

## Objective

Evaluate local language models on a more demanding Python
configuration-validation task, including strict type validation,
normalization, duplicate detection and exception handling.

## Environment

- Windows 11
- AMD Radeon RX 7800 XT, 16 GiB VRAM
- Ollama 0.40.26
- Docker Engine 29.7.2
- Temperature: 0
- Seed: 42
- Context size: 4096 tokens
- Generation limit: 1024 tokens
- Thinking disabled where explicitly supported

## Methodology

Each model received the same task and defective starter implementation.

The reference implementation passed all 15 acceptance tests.
The defective starter passed 3/15 tests.

Each generated implementation was reviewed and evaluated using
the same isolated Docker acceptance-test environment.

Models received one self-repair opportunity using the original
task, their previous implementation, acceptance-test traceback
feedback and the complete status of all 15 acceptance tests.

This feedback method provides more explicit test-status information
than the earlier service-health-summary benchmark.

No generated candidate was manually corrected before evaluation.

## Acceptance Results

| Model | Initial | Repaired | Change | Fixed | Regressions | Final quality | Accepted |
|---|---:|---:|---:|---:|---:|---:|---|
| qwen3:8b | 6/15 | 10/15 | +4 | 4 | 0 | 66.67% | No |
| llama3.1:8b | 8/15 | 8/15 | +0 | 0 | 0 | 53.33% | No |
| gemma3:12b | 6/15 | 7/15 | +1 | 1 | 0 | 46.67% | No |
| phi4:14b | 9/15 | 10/15 | +1 | 1 | 0 | 66.67% | No |
| qwen2.5-coder:14b | 7/15 | 8/15 | +1 | 1 | 0 | 53.33% | No |

Across all five models:

- Initial acceptance tests: 36/75 passed (48.00%).
- Repaired acceptance tests: 43/75 passed (57.33%).
- Improvement: seven additional passing test groups.
- Four models improved their results.
- One model remained unchanged.
- No previously passing test became unsuccessful.
- No model achieved full acceptance.

## Generation Performance

| Model | Initial tokens | Initial tok/s | Repair tokens | Repair tok/s | Repair GPU allocation (GiB) |
|---|---:|---:|---:|---:|---:|
| qwen3:8b | 446 | 84.38 | 545 | 83.23 | 5.195 |
| llama3.1:8b | 478 | 94.42 | 478 | 89.41 | 4.910 |
| gemma3:12b | 718 | 55.85 | 761 | 53.89 | 7.495 |
| phi4:14b | 591 | 55.23 | 609 | 53.59 | 9.076 |
| qwen2.5-coder:14b | 495 | 52.66 | 529 | 49.77 | 8.820 |

All five models reported 100% GPU allocation.

GPU allocation represents the model residency reported by Ollama,
not independently measured peak adapter memory usage.

## Model Observations

### Qwen3 8B

Produced the strongest improvement during self-repair, increasing
its result from 6/15 to 10/15 without introducing test regressions.

Corrected four test groups involving invalid input, root types,
required and unknown root fields, and invalid service fields.

### Phi-4 14B

Produced the strongest initial implementation at 9/15 and reached
10/15 after self-repair.

It corrected invalid JSON and input-type handling but retained
several strict validation defects.

### Qwen2.5-Coder 14B

Improved from 7/15 to 8/15 by correcting invalid input handling.

Its coding specialization did not produce the strongest result
on this particular task.

### Llama 3.1 8B

Returned a byte-identical implementation during self-repair.
Its result remained 8/15.

Some negative test groups may pass because the implementation
rejects inputs for an incorrect reason.

### Gemma 3 12B

Improved from 6/15 to 7/15 through better invalid input handling.

It continued to have problems with normalization, unknown-field
validation and duplicate detection.

## Shared Failure Modes

All five repaired implementations failed the duplicate JSON key
and unsupported-version test groups.

Several implementations incorrectly accepted boolean values
as integers because Python bool is a subclass of int.

Reliable structured-input validation remains an important
weakness for the evaluated models.

## Interrupted Run Recovery

The repair-generation process was interrupted by an unexpected
workstation shutdown.

Two completed model responses were recovered:

- Qwen3 8B
- Llama 3.1 8B

The remaining three model responses were generated after recovery.

The interrupted run was backed up locally, and missing generations
were recreated using the original task and benchmark settings.

All five final candidates were reviewed and verified by SHA256
before acceptance testing.

Cold-loading conditions may differ between recovered and newly
generated responses. Timing data should be interpreted accordingly.

## Limitations

- This benchmark contains one advanced programming task.
- The 15 tests are grouped unittest cases rather than independent
  individual input samples.
- A negative test may pass when an invalid input is rejected for
  an incorrect reason.
- Only one self-repair opportunity was evaluated.
- No model passed all acceptance tests.
- Results do not establish comprehensive model rankings.
- Multi-file changes and repository-level reasoning require
  separate evaluation.

## Conclusion

Qwen3 8B demonstrated the strongest measured self-repair ability,
while Phi-4 14B produced the strongest first attempt.

Both reached 10/15 acceptance tests without introducing new
measured regressions.

The improvement from self-repair supports a test-driven workflow,
but the absence of fully accepted implementations demonstrates
the continued need for automated acceptance gates.

## Reproducibility

- [Benchmark dataset](data/20261227-service-config-validation/)
- [Task requirements](../tasks/service-config-validation/task.md)
- [Defective starter](../tasks/service-config-validation/starter.py)
- [Reference implementation](../tasks/service-config-validation/reference.py)
- [Acceptance tests](../tasks/service-config-validation/test_acceptance.py)

Generated candidates are benchmark artifacts, not production
implementations.

## Next Steps

Evaluate multi-file programming tasks, repository context handling,
persistent execution checkpoints and controlled local-to-cloud
model escalation.
