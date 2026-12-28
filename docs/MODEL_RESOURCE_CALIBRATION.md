# Automatic Model Resource Calibration

## Objective

Evaluate the resource requirements of locally installed language
models before enabling automated inference workloads.

Calibration observations, estimated requirements and execution
admission are treated as separate concepts.

## Architecture

| Module | Responsibility |
|---|---|
| model_metadata | Collect installed model identity and architecture metadata |
| model_resource_estimator | Estimate model and KV-cache requirements |
| model_calibration | Execute bounded resource measurements |
| calibration_registry | Preserve verified calibration evidence in SQLite |
| calibration_admission | Evaluate conservative initial calibration requirements |
| calibration_bootstrap | Perform controlled initial diagnostic generation |
| measured_resource_profiles | Build candidates from repeated measurements |
| measured_profile_admission | Evaluate diagnostic resource readiness |
| measured_diagnostic_router | Select eligible diagnostic models |
| evaluation_resources | Integrate resource checks with unified evaluation |

## Execution safety

The calibration workflow uses the local Ollama API.

No paid or external inference API is required.

Initial automatic calibration is restricted to supported dense
model architectures and conservative resource requirements.

The initial diagnostic workload uses:

- Context size: 4096 tokens
- Maximum generated tokens: 64
- Temperature: 0
- Seed: 42
- Thinking disabled when supported
- Temporary model retention for resource sampling

Model identity, Ollama version, hardware information and available
resources are checked before diagnostic execution.

A model that fails the admission checks must not be automatically
executed through the diagnostic router.

Admission is an estimate-based preflight mechanism. It is not a
guarantee against runtime memory exhaustion.

## Calibration evidence

Calibration evidence is stored in a local SQLite registry.

The registry preserves completed and incomplete measurements,
including model identity, measurement protocol, resource samples
and validation status.

Repeated imports of identical evidence are deduplicated.

Incomplete measurements cannot independently establish a measured
resource profile.

## Measured resource profiles

A diagnostic profile candidate requires at least three eligible
completed calibrations using comparable measurement conditions.

The current repeatability thresholds are:

| Metric | Maximum observed spread |
|---|---:|
| System RAM consumption delta | 1.00 GiB |
| Dedicated GPU memory consumption delta | 0.75 GiB |

Resource requirements incorporate conservative margins.

Measured diagnostic profiles do not automatically authorize
production workloads or larger context windows.

## Initial workstation results

Date: 2026-12-28

Environment:

- Windows 11
- AMD Radeon RX 7800 XT
- 32 GiB installed system RAM
- Ollama 0.40.26
- Nine locally installed language models

Metadata collection succeeded for all nine models.

Resource estimates were generated for 27 model-context scenarios.

### Qwen3.6 27B

A retained calibration produced the following observations:

| Metric | Value |
|---|---:|
| Duration | 143.568 s |
| Resource samples | 55 |
| Active model samples | 8 |
| Observed RAM consumption delta | 5.565 GiB |
| Observed GPU memory consumption delta | 13.475 GiB |

The initial measurement without sufficient model retention was
preserved as incomplete evidence.

### Qwen3 8B

Four completed calibration runs produced these observations:

| Run | RAM delta (GiB) | GPU memory delta (GiB) |
|---|---:|---:|
| 1 | 4.931 | 5.443 |
| 2 | 5.129 | 5.862 |
| 3 | 4.940 | 5.644 |
| 4 | 5.143 | 6.249 |

The first three measurements satisfied the repeatability thresholds.

The fourth measurement was obtained through a real automatic
diagnostic routing experiment.

It increased the observed GPU memory spread to approximately
0.806 GiB, exceeding the configured 0.75 GiB threshold.

The measured profile was consequently marked review-required.

This is an intentional conservative admission decision.
The original measurements and repeatability thresholds were retained.

### Registry status

| Metric | Count |
|---|---:|
| Calibration records | 6 |
| Completed measurements | 5 |
| Incomplete measurements | 1 |
| Distinct calibrated models | 2 |
| Automatically admitted production profiles | 0 |

## Unified Model Evaluation integration

The unified evaluation CLI provides separate operations for:

- Evaluation planning
- Supported benchmark execution
- Resource readiness checks
- Explicit bounded resource calibration

Resource readiness checks do not generate model responses.

Calibration execution requires explicit selection.

The current benchmark execution engine remains restricted to
its supported model and workload configuration.

Successful calibration alone does not establish benchmark
execution support.

## Validation

The complete regression suite contains 441 passing tests.

Live calibration and diagnostic routing were tested separately
from the read-only CLI resource checks.

## Limitations

- GPU performance counter coverage may be partial.
- RAM measurements describe whole-system usage.
- Short diagnostics do not represent full coding workloads.
- Hybrid architecture memory estimates remain incomplete.
- Resource admission is not a runtime memory protection mechanism.
- Measured profiles require further validation before production use.
- Resource profiles are not automatically promoted to production.
- Additional models require workload-specific execution support.

Raw calibration results and local SQLite databases are not
included in the source-code publication.
