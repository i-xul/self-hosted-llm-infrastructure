# Multi-Model Coding Workbench and Hybrid Repair

Benchmark date: 2026-12-27

## Objective

Evaluate a local-first software development workflow using multiple
language models, isolated acceptance tests, progressive repair
and explicitly authorized external model assistance.

## Environment

- Windows 11
- AMD Radeon RX 7800 XT, 16 GiB VRAM
- Ollama
- Python 3.13
- Docker-based isolated candidate execution

## Model Router v0.6

| Version | Capability |
|---|---|
| v0.1 | Automatic model routing |
| v0.2 | Coding loop integration |
| v0.3 | Review gate and cached-response continuation |
| v0.4 | Progressive cross-model repair |
| v0.5 | Local escalation package preparation |
| v0.6 | External response reception and validation |

## Components

| Module | Responsibility |
|---|---|
| bundle_parser.py | Strict multi-file parsing and bounded format recovery |
| multifile_runner.py | Isolated multi-file acceptance testing |
| model_router.py | Bounded model switching and best-result selection |
| routed_loop.py | Local generation and progressive repair |
| routed_resume.py | Continue using previously generated responses |
| escalation.py | Prepare a local escalation package |
| external_response.py | Review and validate external model responses |

## Workflow

1. Generate a candidate using a local language model.
2. Parse and hash the candidate files.
3. Require explicit source approval before execution.
4. Execute trusted acceptance tests inside Docker.
5. Preserve improvements that do not introduce test regressions.
6. Switch to another local model when necessary.
7. Prepare an escalation package if local attempts are exhausted.
8. Receive and review an externally produced correction.
9. Repeat the original acceptance tests.

## Experimental Results

### Automatic Model Routing

Phi-4 14B produced an invalid response format.

The router automatically switched to Qwen2.5-Coder 14B,
which produced a previously reviewed implementation
that passed all 12 acceptance tests.

This verified live model switching rather than only simulated routing.

### Progressive Repair

| Stage | Model | Input | Result |
|---|---|---:|---:|
| Original | Phi-4 14B | - | 9/12 |
| Repair 1 | Qwen2.5-Coder 14B | 9/12 | 11/12 |
| Repair 2 | Gemma 3 12B | 11/12 | Invalid response |
| Repair 3 | Qwen3 8B | 11/12 | 11/12 |

Two subsequent model attempts received the improved implementation.

Neither subsequent model improved the remaining failing test.

The best 11/12 candidate was preserved without test regressions,
and the router correctly requested escalation.

### Hybrid Repair

| Stage | Acceptance result |
|---|---:|
| Original local implementation | 9/12 |
| Best local repair | 11/12 |
| ChatGPT-assisted repair | 12/12 |
| Supplemental tests | 2/2 |

The external correction enforced the exact policy root structure
and excluded Boolean values from integer timestamps.

The external response receiver subsequently reproduced the 12/12
result using the same reviewed candidate.

The original acceptance tests were not modified.

### Regression Tests

All 125 project regression tests passed.

## Security and Control

- Model-generated candidates are not executed before source approval.
- Approval is tied to candidate SHA256 manifest identity.
- Reviewed source code is evaluated in the existing Docker sandbox.
- Infrastructure errors stop routing rather than trigger blind retries.
- Existing passing tests are preserved during progressive repair.
- External model assistance is manually authorized.
- No automatic cloud API requests were made in these experiments.
- Production repositories are not automatically modified.

## Limitations

This is an experimental two-file Python workbench, not yet
a general-purpose autonomous software development agent.

The task set is small and the results must not be interpreted
as comprehensive model capability rankings.

The external response was provided through a manual ChatGPT
handoff, not an automated cloud API integration.

Review continuation replays cached model responses and may
repeat Docker evaluations. It does not repeat those generations.

Passing acceptance tests does not establish general correctness
or production readiness.

## Next Development Objectives

- Generalize task and repository handling.
- Support controlled work on disposable Git branches and worktrees.
- Implement task-aware model selection.
- Strengthen acceptance testing and security review.
- Evaluate explicitly approved cloud-provider integrations.
- Evaluate OpenWALDO integration after the repository workflow is stable.

## Benchmark Data

[Experimental summary](data/20261227-service-health-report-hybrid/summary.json)
