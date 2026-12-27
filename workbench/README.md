# Local AI Coding Workbench

## Objective

Evaluate local language models on practical software
development tasks using reproducible acceptance tests.

The long-term objective is to support local-first software
development with optional, explicitly authorized escalation
to cloud-based models.

## Evaluation Principles

- Use identical tasks for each model.
- Preserve the original task and starter code.
- Evaluate generated code using automated acceptance tests.
- Measure correctness, latency and resource consumption.
- Do not provide reference solutions to evaluated models.
- Keep generated code separate from production repositories.
- Do not execute untrusted model-generated code directly
  on the host without an appropriate isolation mechanism.

## Initial Task

- service-health-summary: repair a Python function that
  summarizes service health check records.

Each task contains:

- task.md: requirements supplied to the model.
- starter.py: intentionally defective implementation.
- reference.py: trusted reference implementation.
- test_acceptance.py: independent acceptance tests.

## Development Roadmap

1. Task structure and acceptance test validation.
2. Local model code generation.
3. Isolated candidate execution.
4. Coding model evaluation.
5. Repository integration.
6. Controlled automated repair.
7. OpenWALDO integration evaluation.
8. Local and cloud model orchestration.

## Initial Four-Model Coding Comparison

The initial evaluation covered Qwen3 8B, Llama 3.1 8B,
Gemma 3 12B and Phi-4 14B.

All models initially passed five out of six acceptance tests.
Qwen3 8B reached six out of six after one self-repair attempt.

The workbench now supports reviewed candidate execution in
Docker, bounded process output, automated repair feedback,
multi-model generation and regression detection.

- [Detailed coding and self-repair results](comparisons/service-health-summary-four-models.md)
- [Extended five-model comparison](comparisons/service-health-summary-five-models.md)
- [Advanced configuration-validation benchmark](comparisons/service-config-validation-five-models.md)
- [Model Router and hybrid repair](comparisons/service-health-report-hybrid.md)
- [Published benchmark dataset](comparisons/data/20261226-service-health-summary/)
