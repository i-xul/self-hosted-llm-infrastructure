# Dynamic Model Evaluation

## Objective

Provide a repeatable, resource-aware evaluation workflow for
locally installed language models.

The evaluation pipeline supports model identity verification,
controlled resource calibration, checkpoint-based execution,
offline token counting and isolated coding acceptance tests.

The long-term objective is to evaluate newly installed models
through a unified workflow with minimal manual configuration.

## Evaluation architecture

The current workflow consists of the following stages:

1. Discover locally installed model metadata.
2. Verify model identity and inference engine version.
3. Estimate resource requirements.
4. Perform controlled workload calibration.
5. Register measured workload profiles.
6. Verify available system and GPU memory.
7. Validate prompt and generation budgets.
8. Execute local benchmark jobs.
9. Persist results in SQLite checkpoints.
10. Review generated coding candidates.
11. Execute approved candidates in Docker.
12. Generate bounded self-repair attempts.
13. Compare acceptance results and generate reports.

Individual stages can be executed and validated independently.

## Implementation

| Module | Responsibility |
|---|---|
| `evaluation_onboarding.py` | Model onboarding |
| `evaluation_workload_calibration.py` | Workload calibration |
| `evaluation_workload_profiles.py` | Measured workload profiles |
| `evaluation_dynamic_admission.py` | Dynamic resource admission |
| `evaluation_tokenizer.py` | Qualified offline token counting |
| `evaluation_engine.py` | Checkpoint-based execution |
| `evaluate_model.py` | Evaluation command-line interface |
| `evaluation_coding.py` | Reviewed coding acceptance |
| `evaluation_repair.py` | Bounded local repair generation |
| `evaluation_unified_report.py` | Unified evidence reporting |

## Resource admission

Measured workload profiles provide model-specific resource
requirements and execution limits.

The dynamic admission workflow checks model identity, workload
profile identity, available RAM, dedicated GPU memory, context
size and generation budget before local generation.

A model may be blocked when current resource availability falls
below the calibrated requirements.

Benchmark workload qualification does not automatically grant
production authorization.

## Offline tokenizer qualification

The optional offline tokenizer uses a locally installed
llama-tokenize executable and the GGUF model data associated
with the selected Ollama model.

Qualification evidence includes:

- Model identity and Ollama version
- Tokenizer executable SHA256
- GGUF model SHA256
- Historical prompt token comparisons
- Model-specific prompt formatting

The currently qualified model templates are:

| Model | Historical comparisons | Exact matches |
|---|---:|---:|
| Qwen3 8B | 4 | 4 |
| Llama 3.1 8B | 4 | 4 |

The resource gate reserves an additional 256 input tokens as a
safety margin.

The measured input token count is compared with the actual
prompt evaluation count returned by Ollama.

A mismatch invalidates the corresponding generation measurement.

Models without qualified tokenizer evidence retain the
conservative input-budget estimation workflow.

Tokenizer qualification must be repeated when relevant model,
template, tokenizer or inference engine identities change.

## Checkpoint persistence

Benchmark execution uses persistent SQLite checkpoints.

Completed jobs are preserved across compatible execution runs.
The checkpoint records the workload profile identity and,
when enabled, the tokenizer qualification binding.

A validation experiment confirmed that changing the tokenizer
qualification report caused the existing execution plan to be
rejected before generation.

The original checkpoint remained unchanged during the rejection
test.

## Evaluation profiles

The evaluation CLI exposes three profiles:

- `quick`
- `standard`
- `full`

The current unified report implementation covers the validated
Quick workflow and its associated self-repair evidence.

Equivalent end-to-end report validation for Standard and Full
profiles remains future work.

## Quick evaluation workflow

The validated Quick profile includes:

| Job | Purpose |
|---|---|
| Finnish | Finnish-language response quality |
| Python | Programming response generation |
| Reasoning | Diagnostic reasoning |
| Service configuration validation | Executable coding task |

The current CLI uses a separate `--coding-only` execution pass
for coding jobs.

Prompt jobs and coding jobs can share a compatible checkpoint.

## Command-line interfaces

Display supported evaluation options:

    python -m workbench.evaluate_model --help

Display supported self-repair options:

    python -m workbench.evaluation_repair --help

Display unified reporting options:

    python -m workbench.evaluation_unified_report --help

### Tokenizer-enabled prompt evaluation

The following example assumes that the workload registry,
tokenizer qualification report and local paths have already
been configured in PowerShell.

    $Options = @(
        "--model", "qwen3:8b"
        "--profile", "quick"
        "--run"
        "--workload-registry", $Registry
        "--tokenizer-report", $Qualification
        "--tokenizer-executable", $Tokenizer
        "--tokenizer-model-root", $ModelRoot
        "--checkpoint", $Checkpoint
    )

    python -m workbench.evaluate_model @Options

### Coding evaluation

Use the same compatible checkpoint and explicitly select
coding execution.

    python -m workbench.evaluate_model @Options --coding-only

Generated source code must pass the applicable review gate
before execution.

### Unified reporting

The reporting module consumes existing benchmark evidence.

    $Options = @(
        "--benchmark", $Benchmark
        "--quick-directory", $Quick
        "--output", $Output
    )

    python -m workbench.evaluation_unified_report @Options

The output directory must not already exist.

The module generates:

- `unified-evaluation.json`
- `unified-evaluation.md`

Report generation does not require new language model
generations or coding candidate executions.

## Coding acceptance and self-repair

Generated coding candidates are identified by their SHA256
digest.

Previously reviewed candidates may be evaluated again when
their contents match the approved digest.

New candidates require review before execution.

Acceptance testing uses the existing isolated Docker runner.

The self-repair comparison records:

- Original and repaired candidate identities
- Original and repaired acceptance results
- Newly passing tests
- Regressed tests
- Persistently unsuccessful tests
- Generated token counts
- Client duration
- Tokenizer measurement evidence

An unchanged total score can conceal individual improvements
and regressions. The reporting module therefore compares
individual test outcomes.

## Validation results

Validation date: 2026-12-29

| Measurement | Result |
|---|---:|
| Automated regression tests | 573 passed |
| Completed Quick jobs | 4/4 |
| Complete Quick responses | 4/4 |
| Exact Quick tokenizer measurements | 4/4 |
| Quick input tokens | 827 |
| Quick generated tokens | 1368 |
| Quick client duration | 194.131 s |
| Self-repair models evaluated | 2 |
| Newly passing acceptance tests | 5 |
| Regressed acceptance tests | 0 |

### Self-repair results

| Model | Original | Repaired | Change |
|---|---:|---:|---:|
| Qwen3 8B | 3/15 | 8/15 | +5 |
| Llama 3.1 8B | 8/15 | 8/15 | 0 |

Neither model achieved full acceptance in this diagnostic task.

The Qwen3 Quick coding candidate matched the previously
evaluated original candidate by SHA256.

The self-repair evidence was collected in separate executions.

See the [published unified evaluation report](../benchmarks/comparisons/qwen3-8b-unified-evaluation.md).

## Privacy and execution boundaries

- Inference remains local in the validated workflow.
- No paid cloud inference API was used in these experiments.
- Generated source code is subject to review before execution.
- Coding acceptance runs use Docker isolation.
- Raw checkpoints and machine-specific resource registries
  remain local.
- Public benchmark reports exclude local filesystem paths.

## Limitations

- Tokenizer qualification currently covers two specific model
  identities and their tested prompt templates.
- Exact historical token measurements do not guarantee exact
  behavior for every future input.
- Resource calibration is hardware and workload dependent.
- Resource availability can change between measurement and
  inference.
- Prompt completion does not establish semantic correctness.
- The coding comparison uses one diagnostic task.
- A single self-repair attempt cannot establish general model
  rankings.
- The complete workflow still contains separate execution and
  review stages.

## Future development

- Extend tokenizer qualification to additional models.
- Evaluate larger coding-specialized language models.
- Extend unified reporting to Standard and Full profiles.
- Automate supported evaluation stages behind one entry point.
- Preserve explicit review boundaries for generated source code.
- Evaluate model selection using practical repository tasks.
