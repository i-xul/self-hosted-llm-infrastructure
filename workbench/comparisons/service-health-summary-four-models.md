# Four-Model Coding and Self-Repair Comparison

Benchmark date: 2026-12-26

## Objective

Evaluate practical Python code repair, instruction following,
automated acceptance testing and self-correction using local
language models.

## Environment

| Item | Value |
|---|---|
| Operating system | Windows 11 |
| GPU | AMD Radeon RX 7800 XT |
| Dedicated GPU memory | 16 GiB |
| Inference engine | Ollama 0.40.26 |
| Docker Engine | 29.7.2 |
| Temperature | 0 |
| Seed | 42 |
| Context size | 4096 |
| Requested generation limit | 1024 |

## Methodology

The service-health-summary task requires repairing a Python
function that summarizes the latest valid service states.

All four models received identical original requirements and
starter code. Reference implementations were not included
in the generation prompts.

Each model received one initial generation attempt and one
self-repair attempt using its own candidate and actual
acceptance test feedback.

Model digests and candidate SHA256 hashes were verified.
Candidates were reviewed before execution in a restricted
Docker environment.

Explicit thinking was disabled for Qwen3. The other models
were evaluated using their normal generation capability.

- Models: 4
- Generation attempts: 8
- Acceptance tests per candidate: 6
- Total acceptance test executions: 48
- Workbench regression tests: 66 passed

## Acceptance and Self-Repair Results

| Model | Before | After | Fixed | Regressions | Final pass rate | Accepted |
|---|---:|---:|---:|---:|---:|---|
| qwen3:8b | 5/6 | 6/6 | 1 | 0 | 100.00% | Yes |
| llama3.1:8b | 5/6 | 5/6 | 0 | 0 | 83.33% | No |
| gemma3:12b | 5/6 | 5/6 | 0 | 0 | 83.33% | No |
| phi4:14b | 5/6 | 5/6 | 1 | 1 | 83.33% | No |

## Generation Performance

| Model | Initial tokens | Initial tok/s | Repair tokens | Repair tok/s |
|---|---:|---:|---:|---:|
| qwen3:8b | 214 | 89.49 | 204 | 87.92 |
| llama3.1:8b | 165 | 96.73 | 182 | 95.47 |
| gemma3:12b | 209 | 58.45 | 209 | 56.71 |
| phi4:14b | 200 | 56.09 | 189 | 55.63 |

Generation throughput is reported separately from model
loading time and complete client request latency.

## Model Observations

### Qwen3 8B

Corrected the latest-valid-state logic and retained working
input validation. All six acceptance tests passed after
one self-repair attempt.

### Llama 3.1 8B

Changed its implementation without correcting invalid-record
handling. The repaired candidate still raised an exception
when processing a non-dictionary record.

### Gemma 3 12B

Returned a byte-identical candidate during self-repair.
The original invalid-record handling error remained.

### Phi-4 14B

Corrected invalid-record handling but introduced a regression
in latest-valid-state selection. The overall pass rate
remained unchanged despite correcting the original defect.

## Conclusions

Qwen3 8B was the only model to complete this particular task
successfully within the two-attempt budget.

The Phi-4 result demonstrates why individual corrected defects
must be tracked separately from newly introduced regressions.

Generation speed and parameter count did not predict
successful task completion in this experiment.

A local-first development workflow should prioritize automated
acceptance testing, regression detection and verified
completion over apparent response quality.

## Limitations

- Only one small Python programming task was evaluated.
- Each model received only one self-repair opportunity.
- This is not a comprehensive coding capability ranking.
- Repository-scale programming was not evaluated.
- Coding-specialized models were not included.
- System RAM and VRAM were not measured in this comparison.
- A different repair budget or prompt may change the results.

## Reproducibility

- [Task requirements](../tasks/service-health-summary/task.md)
- [Starter implementation](../tasks/service-health-summary/starter.py)
- [Acceptance tests](../tasks/service-health-summary/test_acceptance.py)
- [Published benchmark dataset](data/20261226-service-health-summary/)

The dataset contains original and repaired candidates,
model digests, candidate hashes, acceptance outputs and
machine-readable comparison results.

Candidate files are benchmark artifacts, not production
implementations.

## Next Steps

- Evaluate coding-specialized language models.
- Add more demanding programming tasks.
- Evaluate multi-file and repository-level changes.
- Evaluate controlled local model selection.
- Investigate optional cloud escalation with explicit approval.
