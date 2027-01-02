# Roadmap

This document outlines the planned evolution of the self-hosted LLM infrastructure.

The roadmap is intentionally incremental. Each phase should result in a stable, fully working system before moving to the next.

---

# Phase 1 — Local GPU Inference

## Objective

Build a fully functional local inference environment on a Windows 11 workstation.

### Completed

* [x] Install Ollama
* [x] Configure local model storage
* [x] Download and run the first language model
* [x] Verify local REST API
* [x] Verify GPU acceleration on AMD Radeon RX 7800 XT
* [x] Create the initial GitHub repository
* [x] Create the documentation structure
* [x] Create repeatable benchmark prompts
* [x] Compare reasoning vs. non-reasoning modes
* [x] Evaluate additional language models
* [x] Measure response latency
* [x] Measure generation speed
* [x] Measure GPU memory usage
* [x] Measure system memory usage

---

# Phase 2 — Multi-Model Laboratory

## Objective

Transform the project from a single-model setup into a reusable local AI laboratory.

### Completed

* [x] Test additional open-source models
* [x] Compare different model sizes
* [x] Compare Finnish language quality
* [x] Compare programming capabilities
* [x] Compare summarization quality
* [x] Document strengths and weaknesses of each model
* [x] Compare reasoning quality across models

---

# Phase 3 — Multiple Inference Engines

## Objective

Compare different local inference engines.

### Completed

* [x] Evaluate llama.cpp
* [x] Compare Ollama and llama.cpp
* [x] Compare performance
* [x] Compare memory usage
* [x] Compare supported features
* [x] Document architectural differences
* [x] Implement native and controlled benchmark modes
* [x] Verify identical model weights and ChatML prompts
* [x] Compare thinking and non-thinking execution
* [x] Evaluate reasoning response quality
* [x] Publish controlled benchmark results

See the [controlled inference engine comparison](../benchmarks/comparisons/ollama-vs-llama.cpp-qwen3-8b.md).

---

# Phase 3A — Local AI Coding Workbench

## Objective

Develop a practical, quality-focused local AI environment for
software development and HomeLab projects.

### Completed - Initial Coding Workbench

* [x] Establish repeatable coding tasks and acceptance fixtures
* [x] Implement local code generation and controlled self-repair
* [x] Implement restricted Docker candidate execution
* [x] Enforce execution and process output limits
* [x] Implement multi-model generation support
* [x] Compare four local models on the initial coding task
* [x] Evaluate self-repair and detect newly introduced regressions
* [x] Publish initial coding benchmark results

See the [initial coding comparison](../workbench/comparisons/service-health-summary-four-models.md).

* [x] Evaluate Qwen2.5-Coder 14B and publish the [five-model comparison](../workbench/comparisons/service-health-summary-five-models.md).
* [x] Evaluate advanced programming and self-repair using the [configuration-validation benchmark](../workbench/comparisons/service-config-validation-five-models.md).
* [x] Implement multi-file coding tasks, progressive model routing and manually authorized hybrid repair.
* [x] Publish [Model Router v0.6 benchmark results](../workbench/comparisons/service-health-report-hybrid.md).
* [ ] Generalize the workbench to existing repositories and isolated Git worktrees.
* [ ] Evaluate OpenWALDO integration after the repository workflow is stable.

### Planned

* [ ] Evaluate local coding assistant interfaces
* [ ] Establish a sandboxed repository workflow
* [ ] Evaluate coding-specialized language models
* [ ] Evaluate larger models within hardware limits
* [ ] Test repository context handling
* [ ] Evaluate automated code generation and modification
* [x] Run automated acceptance and regression tests
* [ ] Compare practical coding quality across models
* [ ] Evaluate integration with local Git and VSCodium
* [ ] Establish controlled user approval for file changes

### Future Extension — Hybrid AI Orchestration

* [ ] Classify development tasks by complexity
* [ ] Route suitable tasks to local inference
* [ ] Detect failed tests and incomplete responses
* [ ] Evaluate optional escalation to cloud-based models
* [ ] Require approval before transferring private project data
* [ ] Monitor quality, latency and resource consumption

Local execution is preferred whenever its output meets the
required quality and safety standards.

No autonomous commits, pushes or production changes should
occur without explicit user authorization.

---

# Phase 4 — Remote Access

## Objective

Provide secure network access to the local AI interface while keeping inference services protected from unnecessary network exposure.

### Planned

* [ ] Allow secure API access from Ubuntu
* [x] Configure Windows Firewall for Open WebUI LAN access
* [x] Restrict Open WebUI LAN access with Windows Firewall
* [x] Restrict Open WebUI access to the trusted `192.168.1.0/24` subnet
* [x] Test LAN connectivity from another device
* [x] Verify browser-to-GPU inference over the private LAN
* [ ] Evaluate a suitable encrypted VPN or private-network solution for external remote access
* [ ] Test external remote access after a suitable solution has been selected

---

# Phase 5 — Web Interface

## Objective

Provide a dedicated browser-based interface.

### Completed

* [x] Deploy Open WebUI
* [x] Connect to the Windows inference node
* [x] Configure Open WebUI authentication

### Planned

* [ ] Add HTTPS
* [ ] Support multiple users (if needed)

---

# Phase 6 — Monitoring

## Objective

Monitor the local AI infrastructure.

### Planned

* [ ] GPU monitoring
* [ ] VRAM monitoring
* [ ] RAM monitoring
* [ ] CPU monitoring
* [ ] API availability
* [ ] Model status
* [ ] Performance history

---

# Phase 7 — Retrieval-Augmented Generation (RAG)

## Objective

Allow language models to answer questions using locally stored documentation.

### Planned

* [ ] Evaluate embedding models
* [ ] Evaluate vector databases
* [ ] Import local Markdown documentation
* [ ] Import PDF documents
* [ ] Test semantic search
* [ ] Document RAG architecture

---

# Phase 8 — Homelab Integration

## Objective

Integrate the AI platform with existing homelab services.

Possible future integrations include:

* Homelab Hub
* Infrastructure documentation
* Inventory data
* Monitoring data
* Log analysis
* Raspberry Pi projects

---

# Phase 9 — AI Assistants

## Objective

Allow the local language model to perform controlled actions.

Possible future capabilities:

* Tool calling
* Local automation
* Service diagnostics
* Configuration assistance
* Log interpretation
* Infrastructure troubleshooting

Administrative actions should always remain explicitly authorized by the user.

---

# Long-Term Vision

The long-term goal is to build a modular, privacy-first AI platform where:

* inference remains local
* multiple models can coexist
* different inference engines can be compared
* Linux and Windows systems cooperate
* documentation remains comprehensive
* future components can be added without redesigning the entire architecture

The project should evolve into a reusable reference implementation for building secure, self-hosted AI infrastructure.

## Automatic Model Resource Calibration

### Completed

* [x] Automatic installed model metadata collection
* [x] Model and KV-cache resource estimation
* [x] Controlled resource calibration engine
* [x] Persistent calibration evidence registry
* [x] Initial calibration admission policy
* [x] Automatic initial diagnostic calibration
* [x] Calibration repeatability validation
* [x] Measured diagnostic resource profiles
* [x] Measured profile admission checks
* [x] Automatic diagnostic model routing
* [x] Live diagnostic routing validation
* [x] Unified Model Evaluation CLI resource integration
* [x] Regression testing and documentation

### Planned

* [ ] Extend workload-specific resource calibration
* [ ] Improve hybrid model and runtime memory estimation
* [ ] Validate measured profiles for larger workloads
* [x] Extend benchmark execution to four supported larger models
* [x] Integrate isolated coding acceptance tests into unified evaluation
* [x] Integrate single-file and multi-file coding tasks
* [x] Integrate automatic self-repair into unified evaluation
* [x] Integrate resource-aware cross-model repair
* [x] Implement unified benchmark pipeline CLI
* [x] Implement combined quality reporting and repair lineage
* [x] Validate the repair pipeline with simulated inference and real Docker tests
* [ ] Extend automatic benchmark execution to further installed and newly available models
* [ ] Integrate thinking-mode benchmark execution
* [ ] Validate complete live benchmark pipeline execution
* [ ] Integrate mutation testing and repository Quality Gate evaluation
* [ ] Improve interrupted repair recovery
* [ ] Generate evidence-based Model Router recommendations
* [ ] Evaluate production resource profile promotion criteria

Automatic diagnostic admission must remain separate from
production workload authorization.

---

## Dynamic Evaluation Milestone

Validation checkpoint: 2026-12-29

### Completed

- [x] Implement dynamic model onboarding.
- [x] Implement controlled workload calibration.
- [x] Register measured resource profiles.
- [x] Integrate dynamic benchmark resource admission.
- [x] Validate offline tokenizer accuracy for two models.
- [x] Integrate tokenizer-based input admission.
- [x] Bind tokenizer evidence to benchmark checkpoints.
- [x] Validate checkpoint resume and incompatible plan rejection.
- [x] Complete a tokenizer-enabled Quick evaluation.
- [x] Validate Docker-based coding acceptance.
- [x] Compare tokenizer-assisted local self-repair attempts.
- [x] Generate unified JSON and Markdown evaluation reports.

### Remaining work

- [ ] Extend tokenizer qualification to additional local models.
- [ ] Validate Standard and Full evaluation report workflows.
- [ ] Unify supported evaluation stages behind one command.
- [ ] Expand automated coding quality and mutation testing.
- [ ] Evaluate larger models on practical repository tasks.

See [Dynamic Model Evaluation](DYNAMIC_MODEL_EVALUATION.md).

## Profile Reporting and Thinking Evaluation Milestone

- [x] Standard and Full profile reporting
- [x] Automatic thinking capability detection
- [x] Separate thinking workload resource calibration
- [x] Conditional Full-profile thinking execution
- [x] Live Qwen3 8B thinking calibration
- [x] Four-task thinking on/off comparison
- [ ] Complete qualitative review of all final answers
- [ ] Local-first software development pilot

The next implementation milestone is a real repository development
task performed by a local language model with independent acceptance
tests, isolated execution and human approval.

# Local-First Development Pilot

## Completed

* [x] Define a real development task for the local model.
* [x] Generate cross-model comparison module with Qwen3.6 27B.
* [x] Execute isolated Docker acceptance tests.
* [x] Evaluate local self-repair and externally guided repairs.
* [x] Validate against real benchmark report data.
* [x] Complete final quality gate with 43/43 passing tests.
* [x] Integrate the accepted module into the Workbench.
* [x] Expand permanent regression coverage to 651 tests.
* [x] Evaluate Devstral Small 2 24B on a new development task.
* [x] Evaluate local self-repair and external hardening separately.
* [x] Complete Pilot 2 acceptance with 19/19 passing tests.
* [x] Integrate cross-model comparison CLI.
* [x] Expand permanent regression coverage to 673 tests.

## Planned

* [ ] Evaluate Qwen3-Coder 30B-A3B on a real development task.
* [ ] Compare practical development quality across local models.
* [ ] Build a reusable Local-First Development CLI.
* [ ] Automate controlled repair and evidence collection.
* [ ] Evaluate a graphical interface after CLI stabilization.

See [Local-First Development Pilot](LOCAL_FIRST_PILOT.md).

See [Local-First Development Pilot 2](LOCAL_FIRST_PILOT_DEVSTRAL.md).

## Remote AI Workstation Integration

Validation checkpoint: 2027-01-02.

### Completed

- [x] Inventory Ubuntu and Windows environments.
- [x] Validate Windows OpenSSH Server.
- [x] Establish SSH public-key authentication.
- [x] Disable SSH password authentication.
- [x] Restrict the SSH firewall rule to the private LAN.
- [x] Configure and validate the Ubuntu SSH alias.
- [x] Validate remote PowerShell and Python execution.
- [x] Validate remote Workbench resource admission.
- [x] Validate deployed AI-PS v2.1 large-script execution.
- [x] Complete bounded remote Qwen3.6 27B inference.
- [x] Verify GPU allocation and context length.
- [x] Verify model unloading.
- [x] Validate the portable repository AI-PS implementation.
- [x] Document the validated remote workstation workflow.

### Remaining work

- [ ] Validate complete guarded Coding Workbench execution.
- [ ] Review existing Ollama and Docker firewall rules.
- [ ] Validate emergency SSH access from additional devices.
- [ ] Evaluate interrupted remote execution recovery.
- [ ] Evaluate remote editor integration.

See [Remote AI Workstation](REMOTE_WORKSTATION.md).

The next local-first development objective remains
context-specific resource calibration and the Qwen3-Coder
30B-A3B development pilot.
