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

The current execution engine supports non-thinking prompt jobs
for the calibrated Qwen3.6 27B model.

Other planned job types remain pending rather than being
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

The calibrated primary model is:

- Qwen3.6 27B Q4_K_M.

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

These components provide the foundation for future automated
coding evaluation jobs.

## Deferred Evaluation Categories

Further implementation work includes:

- Automated isolated coding acceptance execution.
- Thinking-mode evaluation.
- Additional model calibration and execution support.
- Automated self-repair evaluation.
- Cross-model repair evaluation.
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
