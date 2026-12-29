# Unified Local Model Evaluation

Generated: 2026-12-29T21:26:28.504368+00:00

## Quick Evaluation

- Model: qwen3:8b
- Ollama: 0.40.26
- Model digest: 500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41
- Completed jobs: 4/4
- Complete answers: 4/4
- Exact tokenizer matches: 4/4
- Input tokens: 827
- Generated tokens: 1368
- Total client duration: 194.131 s

## Benchmark Performance

| Job | Input | Output | Tokens/s | Client time (s) | Complete |
|---|---:|---:|---:|---:|---|
| prompt:finnish:r1:off | 87 | 135 | 91.02 | 40.21 | True |
| prompt:python:r1:off | 92 | 509 | 89.60 | 70.77 | True |
| prompt:reasoning:r1:off | 101 | 283 | 90.08 | 41.31 | True |
| coding:service-config-validation:r1:off | 547 | 441 | 88.61 | 41.83 | True |

## Tokenizer Accuracy

| Job | Predicted | Actual | Absolute difference |
|---|---:|---:|---:|
| prompt:finnish:r1:off | 87 | 87 | 0 |
| prompt:python:r1:off | 92 | 92 | 0 |
| prompt:reasoning:r1:off | 101 | 101 | 0 |
| coding:service-config-validation:r1:off | 547 | 547 | 0 |

## Coding Acceptance

- Passed: 3/15
- Failures: 5
- Errors: 7
- Accepted: False
- Candidate SHA256: 8ffaa81df17685913e97394e15d5cccb4e11901b0ac6b2fa81ac8cb2cd220c08

## Self-Repair Comparison

| Model | Before | After | Change | Gained | Regressed | Accepted |
|---|---:|---:|---:|---:|---:|---|
| qwen3:8b | 3/15 | 8/15 | +5 | 5 | 0 | False |
| llama3.1:8b | 8/15 | 8/15 | +0 | 0 | 0 | False |

## Self-Repair Performance

| Model | Input | Output | Tokens/s | Duration (s) | Feedback |
|---|---:|---:|---:|---:|---|
| qwen3:8b | 2009 | 487 | 84.31 | 47.10 | full |
| llama3.1:8b | 2102 | 543 | 90.29 | 44.22 | full |

### qwen3:8b

- Original SHA256: 8ffaa81df17685913e97394e15d5cccb4e11901b0ac6b2fa81ac8cb2cd220c08
- Repaired SHA256: 0bfd78cee30b0b09c9b3b3b40a50400ea79ff52b9841ea75dcc8a2f379ab8245
- Candidate changed: True
- Matches Quick candidate: True
- Original pass rate: 20.0%
- Repaired pass rate: 53.33%

#### Newly passing tests

- test_duplicate_names_and_case_sensitivity
- test_invalid_service_fields
- test_minimal_configuration
- test_required_and_unknown_root_fields
- test_trim_and_sort

#### Regressions

- None

#### Persistently unsuccessful tests

- test_duplicate_json_keys
- test_invalid_json_and_input_type
- test_invalid_optional_fields
- test_invalid_ports
- test_invalid_root_type
- test_invalid_services_type
- test_unsupported_version

### llama3.1:8b

- Original SHA256: c16083c38146e751d1d7020848f5e129786b77a4d6831034bf2f393ddd337c63
- Repaired SHA256: 76e3a7eee9b5163b6ab26fa10b768d9fec1fcfcfe7a5423a03ad58060ade25c3
- Candidate changed: True
- Matches Quick candidate: False
- Original pass rate: 53.33%
- Repaired pass rate: 53.33%

#### Newly passing tests

- None

#### Regressions

- None

#### Persistently unsuccessful tests

- test_duplicate_json_keys
- test_duplicate_names_and_case_sensitivity
- test_explicit_values_and_boundaries
- test_invalid_json_and_input_type
- test_minimal_configuration
- test_trim_and_sort
- test_unsupported_version

## Summary

- Improved models: 1/2
- Unchanged models: 1
- Regressed models: 0
- Fully accepted models: 0
- Newly passing tests: 5
- Regressed tests: 0

## Methodology and Limitations

- Quick evaluation and self-repair evidence originate from separate runs.
- A matching candidate digest establishes identical candidate contents.
- Completed generation does not establish answer correctness.
- Prompt response quality requires separate manual evaluation.
- Generation speed excludes model loading and prompt processing.
- Client duration may include model loading and resource checks.
- Tokenizer accuracy applies only to the evaluated inputs and identities.
- Coding quality is measured using one diagnostic acceptance suite.
- One repair attempt per model is insufficient for general rankings.
- Report generation performs no new inference or candidate execution.
