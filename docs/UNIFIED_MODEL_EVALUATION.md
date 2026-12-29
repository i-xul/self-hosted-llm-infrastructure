# Unified Model Evaluation Suite

## Objective

Provide a repeatable local evaluation system for determining
whether a language model is suitable for practical software
development and general technical assistance.

The long-term objective is to evaluate newly available models
through one command, using reproducible test profiles and
automated quality measurements.

## Current Development Status

The initial evaluation infrastructure is operational.

Implemented:

- Versioned evaluation catalog with fixture integrity checks.
- Quick, standard and full evaluation planning profiles.
- Persistent SQLite evaluation checkpoints.
- Sequential local prompt execution.
- Model digest and Ollama version verification.
- Resource admission before generation.
- Configurable maximum number of execution jobs.
- Soft execution time budget.
- Interrupted-job recovery primitives.
- Read-only JSON and Markdown benchmark reporting.

The execution engine supports non-thinking prompt and coding
jobs for four explicitly supported model configurations.

Coding acceptance, self-repair and cross-model repair are
available through the unified evaluation pipeline.

Unsupported job types remain pending rather than being
silently reported as completed.

## Evaluation Profiles

| Profile | Planned jobs | Purpose |
|---|---:|---|
| Quick | 4 | Initial model suitability screening |
| Standard | 13 | General evaluation |
| Full | 51 | Repeated and extended evaluation |

The full profile contains conditional thinking-mode jobs.

The planned job counts describe catalog coverage, not the
number of job types currently supported by the execution engine.

## Planning

Example command:

    python -m workbench.evaluate_model --model qwen3.6:27b-q4_K_M --profile quick --plan

Planning validates the evaluation catalog without starting
language model inference.

## Execution

Example PowerShell command:

    python -m workbench.evaluate_model --model qwen3.6:27b-q4_K_M --profile quick --run --max-jobs 1 --checkpoint F:/AI/benchmarks/example/checkpoint.sqlite3

Run mode requires a persistent checkpoint.

Execution checkpoints are separate from planning-only
checkpoints because execution also records model identity and
generation settings.

## Resuming Evaluation

Repeat the same execution command using the same checkpoint.

The execution engine preserves completed results and selects
the next supported pending job.

Checkpoint compatibility is validated against:

- Evaluation catalog identity.
- Selected model and profile.
- Model digest.
- Ollama version.
- Execution configuration.
- Job manifest.

A changed configuration must use a separate checkpoint.

## Interrupted Execution

A claimed job is persisted before inference begins.

If its runner terminates unexpectedly, the job remains marked
as running until recovery is explicitly authorized.

The previous runner and its inference request must be confirmed
terminated before an interrupted job is recovered.

Recovery restores interrupted jobs to pending without erasing
completed results or previous attempt counters.

Physical power-loss durability has not been independently
validated.

## Time Budget

The optional time budget is checked between evaluation jobs.

It prevents additional jobs from being started after the
budget is reached, but does not forcibly interrupt active
generation.

## Resource Admission

The resource-aware Model Router uses physical RAM availability,
GPU memory measurements, installed model identity and calibrated
resource estimates.

Current resource measurements are estimates and are not a
continuous hard runtime memory limit.

The supported benchmark model configurations are:

- `qwen3.6:27b-q4_K_M`
- `devstral-small-2:24b`
- `qwen3-coder:30b-a3b-q4_K_M`
- `qwen2.5-coder:32b-instruct-q4_K_M`

Execution remains conditional on current resource admission,
model identity and the supported workload configuration.

An installed model is not automatically an admitted
benchmark model.

## Reporting

Example command:

    python -m workbench.evaluation_report --checkpoint F:/AI/benchmarks/example/checkpoint.sqlite3 --output F:/AI/benchmarks/example/report-001 --dataset-kind live

The reporting module produces:

- report.json
- report.md

Reports include execution progress, model metadata, token
counts, generation performance, completion information and
individual job results.

Reporting does not modify the source checkpoint or start
additional inference.

Completed generation does not establish answer correctness.

## Initial Live Validation

Validation date: 2026-12-27.

| Item | Value |
|---|---|
| GPU | AMD Radeon RX 7800 XT |
| Dedicated GPU memory | 16 GiB nominal |
| Model | Qwen3.6 27B Q4_K_M |
| Ollama | 0.40.26 |
| Context size | 8192 |
| Generation limit | 2048 |
| Temperature | 0 |
| Seed | 42 |

Two prompt jobs were completed using separate invocations of
the same persistent evaluation checkpoint.

| Benchmark | Tokens | Generation speed | Client duration |
|---|---:|---:|---:|
| Finnish | 327 | 7.29 tok/s | 162.51 s |
| Python | 696 | 9.12 tok/s | 194.33 s |

Results:

- Completed jobs: 2 of 4.
- Total generated tokens: 1023.
- Mean generation speed: 8.21 tokens/s.
- Weighted generation speed: 8.44 tokens/s.
- Failed jobs: 0.
- Complete answers: 2.
- Paid cloud API requests: 0.

The Python benchmark resumed without rerunning the earlier
Finnish benchmark.

A separate checkpoint copy was used to validate recovery
following an abruptly terminated child process.

Recovery succeeded using simulated inference and preserved
the original checkpoint byte-for-byte.

## Relationship to Repository Workbench

The evaluation suite builds on the existing local Workbench
infrastructure, including:

- Repository context construction.
- Isolated Git worktrees.
- Docker-based acceptance testing.
- Local model routing and repair chaining.
- External correction intake.
- Repository quality evaluation.
- AST-based unchanged-candidate detection.
- Resource-aware model selection.
- Adaptive generation budgets.

These components now support controlled coding evaluation,
isolated acceptance testing and bounded repair workflows.

## Deferred Evaluation Categories

Further implementation work includes:

- Thinking-mode evaluation.
- Automatic execution support for further newly available models.
- Complete live pipeline validation across supported models.
- Improved interrupted repair recovery.
- Real repository coding tasks.
- Mutation testing.
- Quality Gate integration.
- Historical cross-model comparison.
- Automatic Model Router recommendations.

The test suite should prioritize practical correctness,
instruction following and useful code quality rather than
generation speed alone.

## Data Storage

Large model files, evaluation databases and local benchmark
artifacts remain outside the source repository.

Source code and reproducible evaluation fixtures are versioned
in Git.

## Validation

At the initial reporting milestone, the project regression
suite contained 333 passing automated tests.

This count describes project tests, not 333 separate model
benchmark executions.

## Automatic resource calibration

The unified evaluation CLI supports two additional operations:

| Option | Purpose |
|---|---|
| --resource-check | Inspect resource readiness without inference |
| --calibrate | Explicitly execute one bounded calibration |

Resource operations use the following inputs:

- --model
- --metadata
- --calibration-registry
- --resource-output, required for calibration output

Resource checks and calibration remain separate from normal
benchmark checkpoint execution.

Resource readiness requires both an eligible resource decision
and support in the benchmark execution engine.

Measured diagnostic evidence does not automatically authorize
full benchmark workloads.

See [Automatic Model Resource Calibration](MODEL_RESOURCE_CALIBRATION.md)
for architecture, safety rules, initial measurements and limitations.

## Unified Evaluation Pipeline

Implementation milestone: 2026-12-29.

The unified pipeline connects checkpoint-based generation,
coding candidate extraction, isolated Docker acceptance,
self-repair, resource-aware alternative model selection
and combined quality reporting.

### Initial execution

Example command:

    python -m workbench.evaluation_pipeline --model qwen3.6:27b-q4_K_M --profile quick --output F:/AI/benchmarks/example-pipeline --run

The same output directory can be reused to continue pending
generation jobs without repeating completed jobs.

The optional `--max-jobs` argument limits generation work
within one invocation.

### Coding tasks

| Task | Acceptance tests |
|---|---:|
| Service configuration validation | 15 |
| Multi-file service health report | 12 |
| Service health summary | 6 |
| Total fixture coverage | 33 |

Coding candidates are preserved separately from task fixtures.
Candidate identity is verified using SHA256 hashes or
multi-file manifest hashes.

### Source approval

Generated source code must be reviewed before execution.

The pipeline exports candidates for manual inspection.

To authorize an initial candidate, invoke the pipeline with
the same model, profile and output directory, using:

    --approve JOB_ID=SHA256

The approved candidate is executed using the restricted
Docker acceptance runner.

Generation and source approval are separate operations.

### Self-repair and model routing

An unsuccessful acceptance result can initiate a bounded
repair workflow using:

    --repair-job JOB_ID

The pipeline first evaluates a self-repair attempt and can
subsequently select an eligible alternative model.

Resource admission is checked before alternative generation.

A repaired candidate requires separate source approval:

    --approve-repair REPAIR_ID=SHA256

Successful acceptance prevents unnecessary further repair.

Original results, repair lineage and acceptance evidence
are preserved.

The current pipeline does not provide fully autonomous
recovery from every interrupted repair operation.

### Quality reporting

Combined reports distinguish live model generations from
simulated inference.

Initial generation, self-repair and cross-model repair
results are reported separately.

A completed response or syntactically valid candidate is
not automatically classified as a correct answer.

Natural-language quality still requires manual evaluation.

### Live coding validation

Qwen3.6 27B was evaluated using actual local model inference
and subsequent isolated Docker acceptance.

| Task | Acceptance results |
|---|---:|
| Service configuration validation | 15/15 |
| Multi-file service health report | 12/12 |
| Total | 27/27 |

These results cover two coding tasks and do not establish
general software engineering reliability.

### Integrated repair validation

The end-to-end repair pipeline was validated using simulated
model responses and real Docker acceptance testing.

| Stage | Result |
|---|---|
| Initial acceptance | 3/15 |
| Self-repair | Invalid candidate detected |
| Alternative model routing | Successful |
| Repaired acceptance | 15/15 |
| Explicit source approval | Preserved |
| Original checkpoint | Preserved |
| Additional generation after acceptance | Prevented |
| Simulated generations | 6 |
| New real inference requests | 0 |
| Cloud API requests | 0 |

The repair simulation validates orchestration behavior,
not the actual repair quality of the named language models.

### Regression validation

The complete project regression suite contained 496 passing
automated tests at this implementation milestone.

### Remaining limitations

- Execution support currently covers four model configurations.
- Thinking-mode execution remains incomplete.
- The full profile is not yet a completely automated quality evaluation.
- Manual source approval remains mandatory.
- Complete live end-to-end repair validation is still required.
- Repository-level mutation testing and Quality Gate integration
  remain separate development objectives.
- No paid cloud API integration is required or enabled by
  this workflow.
