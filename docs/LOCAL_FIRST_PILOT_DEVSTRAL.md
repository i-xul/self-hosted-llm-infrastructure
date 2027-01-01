# Local-First Development Pilot 2

## Devstral Small 2 24B

Date: 2027-01-01

## Objective

Evaluate a locally generated implementation of a real
Workbench development feature using externally defined
requirements, isolated acceptance tests, local self-repair
and controlled external assistance.

The implementation extends the cross-model evaluation
comparison module created during the first development pilot.

## Environment

| Item | Value |
|---|---|
| Model | Devstral Small 2 24B |
| Ollama model | devstral-small-2:24b |
| Inference engine | Ollama 0.40.26 |
| GPU | AMD Radeon RX 7800 XT, 16 GiB |
| Operating system | Windows 11 |
| Candidate validation | Isolated Docker execution |
| Development workflow | Local-first, externally assisted |

Model digest:

`24277f07f62db8f9cb68e9dfc679ea1818a7fbac47a50eff0a701d3f645b63c8`

## Implemented feature

The module `workbench/evaluation_cross_model_cli.py`
provides a command-line interface for comparing two
existing model evaluation reports.

It delegates comparison calculations to the existing
`workbench.evaluation_cross_model` module.

The CLI supports:

- Reading two compatible UTF-8 JSON evaluation reports.
- Producing exact JSON comparison results.
- Producing a readable Markdown comparison report.
- Reporting paired jobs and completed answers.
- Comparing generation speed, client duration and token counts.
- Representing unavailable metrics using N/A.
- Rejecting invalid input and conflicting output paths.
- Preserving existing files and input reports.
- Exclusive output file creation.
- Cleanup of newly created output files after write failures.
- Mandatory output arguments.

No new inference requests are required to compare existing reports.

## Local development results

| Stage | Passed | Total |
|---|---:|---:|
| Initial local candidate | 11 | 15 |
| First local self-repair | 15 | 15 |
| Expanded quality evaluation | 16 | 19 |
| Final local self-repair | 17 | 19 |
| Externally assisted hardening | 19 | 19 |
| Permanent module tests | 22 | 22 |
| Complete repository regression suite | 673 | 673 |

The initial response included explanatory text in addition
to the generated Python implementation.

One complete and unambiguous Python source block was
recovered without requesting another generation.

The first candidate failed four acceptance tests related
to expected error handling. The first local self-repair
corrected these failures.

Additional quality tests identified three remaining problems:

- Incomplete rollback after partial JSON output writes.
- Incomplete rollback after partial Markdown output writes.
- Acceptance of non-finite numeric output values.

The final local repair corrected the non-finite numeric
output failure but did not resolve either rollback failure.

The final independent local result was therefore 17/19.

## Local generation measurements

| Stage | Prompt tokens | Generated tokens |
|---|---:|---:|
| Initial implementation | 3209 | 2281 |
| First self-repair | 3497 | 2066 |
| Final self-repair | 3666 | 2390 |
| Total | 10372 | 6737 |

These counts describe the three completed local source
generation requests, not total experimental wall-clock time.

Resource admission checks and source recovery did not require
additional model generation.

Memory pressure from other applications initially prevented
resource admission. Generation proceeded after sufficient
memory was made available without bypassing admission policy.

## External hardening

A targeted correction was prepared in ChatGPT chat
after the local repair budget was exhausted.

The correction:

- Registers file ownership immediately after exclusive creation.
- Cleans up newly created partial output files on failure.
- Handles stream closing failures within the error boundary.
- Enforces strict JSON serialization.
- Requires both output arguments as specified in the task.

The same 19 acceptance tests were executed again without
changing their acceptance criteria.

Both remaining rollback failures were corrected.
No previously passing tests regressed.

The original local score remains 17/19.
The externally assisted score is recorded separately as 19/19.

No paid cloud API was used.

## Repository integration

The externally hardened implementation was integrated
without further source modifications.

Permanent tests use the real repository comparison module
instead of the embedded Docker-only dependency.

The original 19 acceptance tests were preserved.
Three additional integration tests verify:

- Required JSON output argument.
- Required Markdown output argument.
- Real Python module execution.

All 22 module tests and all 673 repository regression tests
passed.

Accepted integrated implementation SHA256:

`f230280ce4beef8f8e97b9dd33223ce8f3e5430ac99cf6784465ae88629f7f15`

Final independent local candidate SHA256:

`cf030aa2d0f301a5d09e9be8738673b388079582af2bf3efc8ccb1cc0e31e3ec`

Permanent regression test SHA256:

`32c38d008c152c2ac4ea7f4c0750ecdb60d8504141ef1aa9884b4bbc724dc771`

The existing comparison module was not modified.

Original local candidates, intermediate repair results,
acceptance evidence and the external correction diff remain
preserved in the local benchmark archive.

## Usage

Run from the repository root:

    python -m workbench.evaluation_cross_model_cli --help

Compare two compatible evaluation report files:

    python -m workbench.evaluation_cross_model_cli --left left.json --right right.json --json-output comparison.json --markdown-output comparison.md

Replace the example input paths with actual evaluation
profile report paths.

Both output files must be new files.
Their parent directories must already exist.

Run the complete regression suite:

    python -m unittest discover -s tests -q

## Conclusions and limitations

Devstral successfully generated the majority of the
implementation and corrected several defects through
local self-repair.

External assistance remained necessary for the final
file-writing safety requirements.

Local and externally assisted results must remain separate
when comparing model performance.

The first and second development pilots used different
tasks and acceptance suites. Their scores are not directly
comparable as a general model ranking.

The passing tests establish correctness for the tested
scenarios. Output cleanup is not a filesystem transaction
or a guarantee against every possible concurrent filesystem
change or process interruption.

This pilot demonstrates a practical hybrid development
workflow rather than fully autonomous software development.

## Next steps

- Evaluate Qwen3-Coder 30B-A3B on another real development task.
- Build a reusable Local-First Development CLI.
- Automate local generation, repair and evidence collection.
- Preserve explicit quality gates and user approval.
- Evaluate a graphical interface after CLI stabilization.
