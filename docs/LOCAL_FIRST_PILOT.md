# Local-First Development Pilot

## Overview

Date: 2026-12-30

The first Local-First Development Pilot evaluated whether a local
language model could implement a real feature for the existing
LLM evaluation workbench.

The objective was practical development quality rather than
maximum generation speed.

## Environment

| Item | Value |
|---|---|
| Model | Qwen3.6 27B |
| Ollama model | qwen3.6:27b-q4_K_M |
| Quantization | Q4_K_M |
| Inference engine | Ollama 0.40.26 |
| GPU | AMD Radeon RX 7800 XT, 16 GiB |
| Operating system | Windows 11 |
| Execution policy | Local inference |
| Candidate validation | Isolated Docker execution |

## Implemented feature

The module `workbench/evaluation_cross_model.py` implements
`compare_model_reports(left, right)`.

It compares existing benchmark profile reports without executing
additional inference requests.

The implementation:

- Validates report structures and dataset compatibility.
- Rejects duplicate job identifiers.
- Matches completed jobs by identifier.
- Counts completed answers using strict Boolean semantics.
- Compares generation speed, client duration and generated tokens.
- Calculates each metric using pairs with valid observations.
- Excludes invalid, negative and non-finite numeric values.
- Excludes values outside the finite floating-point range.
- Uses overflow-resistant mean calculations.
- Preserves both input reports.

Live and simulated datasets must not be mixed.

## Development methodology

1. Define the implementation requirements externally.
2. Generate the implementation with the local model.
3. Review the generated source without executing it on the host.
4. Execute the reviewed candidate in Docker.
5. Provide acceptance failures to the local model.
6. Apply restricted, externally guided repair attempts.
7. Perform additional robustness and qualitative checks.
8. Validate against real benchmark report data.
9. Integrate the accepted implementation into the repository.
10. Execute the complete host-side regression suite.

The initial source and subsequent repair expressions were generated
locally. Task design, acceptance criteria, review, repair guidance
and integration scaffolding received external assistance.

This was not fully autonomous software development.

## Acceptance results

| Stage | Passed | Total |
|---|---:|---:|
| Initial acceptance | 29 | 29 |
| Additional robustness | 5 | 5 |
| Real-data integration | 3 | 3 |
| Final quality policy | 6 | 6 |
| Final candidate acceptance | 43 | 43 |
| Permanent new repository tests | 40 | 40 |
| Complete repository regression suite | 651 | 651 |

The original implementation passed the initial acceptance suite
but failed additional robustness scenarios.

Later repair attempts corrected most of these problems. External
review identified an evaluation-order issue involving unhashable
values and additional numeric edge cases.

The final restricted repair generated 59 tokens locally and
completed generation in approximately 127.4 seconds.

The final candidate passed all 43 approved acceptance tests before
repository integration.

The original exploratory quality suite remains preserved separately.
It scored 5/6 after the final repair because its oversized-integer
expectation was replaced by the explicitly approved numeric policy.

The original exploratory result was not counted as a passing test.

## Integrated implementation

Module:

- `workbench/evaluation_cross_model.py`

Permanent test suites:

- `tests/test_evaluation_cross_model.py`
- `tests/test_evaluation_cross_model_robustness.py`
- `tests/test_evaluation_cross_model_quality.py`

Accepted implementation SHA256:

`0364ec6d861c3ff9a126df00977fa798814d6ab4fb10e91e1603c12168d25c92`

The implementation was integrated without source modifications.

Three tests using actual benchmark report data were executed
separately. Their local data files are not included in the repository.

## Usage

Import `compare_model_reports` from
`workbench.evaluation_cross_model` and pass two compatible profile
report dictionaries.

The first pilot implemented the Python API.
The dedicated comparison CLI was added in the subsequent
[Local-First Development Pilot 2](LOCAL_FIRST_PILOT_DEVSTRAL.md).

Run the complete test suite from the repository root using:

    python -m unittest discover -s tests -q

## Conclusions

Qwen3.6 27B successfully contributed a usable production-oriented
module to the evaluation workbench.

However, passing the initial acceptance tests was insufficient
to demonstrate complete correctness. Additional validation and
externally guided repairs remained necessary.

The pilot supports a hybrid development workflow in which:

- Local models produce implementation code.
- Automated acceptance tests provide objective feedback.
- External models may assist with planning and difficult reviews.
- The user retains control over integration and publication.

No paid cloud API was used during this pilot.

## Next steps

- Completed: Evaluate Devstral Small 2 24B on a new real development task.
- Compare practical local development quality between models.
- Build a reusable Local-First Development CLI.
- Improve controlled repair and review workflows.
- Evaluate a graphical interface after the CLI workflow is stable.
