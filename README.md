# Self-Hosted LLM Infrastructure

A practical project documenting the design, deployment and evolution of a privacy-first, self-hosted Large Language Model (LLM) infrastructure.

The goal is to build a modular AI platform capable of running modern open-source language models entirely on local hardware while remaining secure, reproducible and easy to extend.

The objective is to build a modular AI platform where language models run entirely on local hardware while remaining secure, well-documented and easy to extend.

This repository focuses on the infrastructure surrounding local AI rather than a single language model or inference engine.

---

## Project Goals

* Build a fully self-hosted AI environment
* Keep all inference on local hardware
* Utilize GPU acceleration for efficient inference
* Compare multiple open-source language models
* Compare multiple inference engines
* Benchmark performance using repeatable test methods
* Document every major architectural decision
* Maintain strong security and privacy principles
* Support future Linux integration and remote access

---

## Current Status

**Current milestone:** Phase 2 – Multi-Model Laboratory and Local Web Interface

Completed:

* ✔ Ollama installed on Windows 11
* ✔ Dedicated local model storage configured
* ✔ Local Ollama REST API verified
* ✔ AMD GPU acceleration verified
* ✔ Four local language models deployed and benchmarked
* ✔ Repeatable benchmark framework implemented
* ✔ Performance leaderboard implemented
* ✔ Manual response-quality evaluation implemented
* ✔ Local model registry implemented
* ✔ Docker Desktop with WSL 2 backend installed and verified
* ✔ Open WebUI deployed as a Docker container
* ✔ Open WebUI connected successfully to the Windows-hosted Ollama service
* ✔ Browser-based inference verified with 100% GPU model execution
* ✔ Open WebUI access and GPU-accelerated inference verified from another private LAN device

Current inference engine:

* Ollama

Current interface:

* Open WebUI
* Ollama CLI and local REST API remain available for testing and administration

Currently benchmarked models:

* Qwen3 8B
* Gemma 3 12B
* Llama 3.1 8B
* Phi-4 14B

---

## Benchmarked Models

| Model | Parameters | GPU placement | Generation speed | Initial result |
|---|---:|---|---:|---|
| Qwen3 8B | 8.2B | 100% GPU | approximately 74–75 tok/s | Faster and more responsive |
| Gemma 3 12B | 12.2B | 100% GPU | approximately 46–48 tok/s | Stronger initial Finnish-language quality |
| Llama 3.1 8B | 8.0B | 100% GPU | approximately 78 tok/s | Fastest tested model, but weakest current quality score |
| Phi-4 14B | 14.7B | 100% GPU | approximately 46 tok/s | Stronger Finnish than Qwen3, but weaker overall quality |

Detailed comparison:

- [Qwen3 8B vs. Gemma 3 12B vs. Llama 3.1 8B vs. Phi-4 14B](benchmarks/comparisons/qwen3-vs-gemma3-vs-llama3.1-vs-phi4.md)
- [Earlier comparison: Qwen3 8B vs. Gemma 3 12B](benchmarks/comparisons/qwen3-8b-vs-gemma3-12b.md)
- [Local LLM Performance Leaderboard](benchmarks/LEADERBOARD.md)

---

## Model Registry

The project includes a local model registry that combines information from:

- the version-controlled model registry
- models currently installed in Ollama
- completed benchmark master summaries
- manual quality evaluations

Run the registry with:

```powershell
python .\benchmarks\registry.py
```

The registry reports:

- registered and installed models
- registered models missing from Ollama
- installed models missing from the registry
- benchmark status
- latest benchmark date
- thinking mode
- repeat count
- average generation speed
- manual overall quality score

---

## Current Architecture

```text
              Browser
                 │
                 ▼
             Open WebUI
        Docker Desktop / WSL 2
          localhost:3000
                 │
                 │ host.docker.internal:11434
                 ▼
               Ollama
          Windows 11 host
                 │
                 ▼
        Local language models
                 │
                 ▼
      AMD Radeon RX 7800 XT
            16 GB VRAM
```

Open WebUI provides the browser-based interface while Ollama remains installed directly on the Windows 11 host and performs model inference using the AMD GPU.

The Open WebUI container reaches the host Ollama service through:

```text
http://host.docker.internal:11434
```

Ollama is intentionally kept outside the Open WebUI container so that the existing Windows GPU inference environment remains independent from the interface layer.

A more detailed architecture description is available in the project documentation.

---

## Documentation

| [`ARCHITECTURE.md`](docs/ARCHITECTURE.md) | System architecture and future design |
| [`PROJECT_PRINCIPLES.md`](docs/PROJECT_PRINCIPLES.md) | Design philosophy and development principles |
| [`ROADMAP.md`](docs/ROADMAP.md) | Planned project evolution |
| [`INSTALLATION.md`](docs/INSTALLATION.md) | Installation process and configuration |
| [`HARDWARE.md`](docs/HARDWARE.md) | Hardware platform |
| [`MODELS.md`](docs/MODELS.md) | Language model evaluations |
| [`BENCHMARKS.md`](docs/BENCHMARKS.md) | Benchmark methodology |
| [`SECURITY.md`](docs/SECURITY.md) | Security architecture and principles |
| [`LEADERBOARD.md`](benchmarks/LEADERBOARD.md) | Automatically generated local LLM performance ranking |
| [Model comparison](benchmarks/comparisons/qwen3-8b-vs-gemma3-12b.md) | Performance and response-quality comparison |

---

## Planned Development

The project is expected to evolve through the following stages:

1. Local GPU inference
2. Multi-model laboratory
3. Multiple inference engines
4. Secure remote access
5. Web-based interface
6. Monitoring
7. Retrieval-Augmented Generation (RAG)
8. Homelab integration
9. AI assistants and tool calling

Detailed planning is available in `docs/ROADMAP.md`.

---

## Repository Structure

```text
self-hosted-llm-infrastructure/
│
├── benchmarks/
│   ├── LEADERBOARD.md
│   ├── leaderboard.py
│   ├── leaderboard/
│   ├── comparisons/
│   │   └── qwen3-8b-vs-gemma3-12b.md
│   ├── prompts/
│   ├── registry.py
│   ├── registry/
│   │   ├── __init__.py
│   │   ├── benchmarks.py
│   │   ├── loader.py
│   │   ├── models.json
│   │   ├── ollama.py
│   │   └── output.py
│   └── results/
|
├── docs/
│   ├── ARCHITECTURE.md
│   ├── BENCHMARKS.md
│   ├── HARDWARE.md
│   ├── INSTALLATION.md
│   ├── MODELS.md
│   ├── PROJECT_PRINCIPLES.md
│   ├── ROADMAP.md
│   └── SECURITY.md
│
├── screenshots/
│
├── .gitignore
├── LICENSE
└── README.md
```

---

## Design Philosophy

The project follows several core principles:

* Privacy first
* Local-first operation
* Security by default
* Modular architecture
* Reproducible deployment
* Benchmark before conclusions
* Incremental development
* Comprehensive documentation

The complete philosophy is documented in `docs/PROJECT_PRINCIPLES.md`.

---

## Project Status

This project is under active development.

Architectural decisions, benchmark methodologies and implementation details will continue to evolve as new models and inference technologies become available.

---

## Long-Term Vision

The long-term goal is to create a reusable reference implementation for building secure, privacy-focused AI infrastructure using consumer hardware.

Future versions may include:

* Multiple inference engines
* Local document search (RAG)
* Open WebUI
* AI-assisted homelab management
* Infrastructure monitoring
* Secure remote access
* Controlled tool calling
* Automation workflows

---

## License

This project is released under the MIT License.


## Controlled Inference Engine Comparison

Ollama and direct llama.cpp have been evaluated using identical
Qwen3 8B Q4_K_M model weights and controlled ChatML prompts.

| Metric | Ollama | llama.cpp |
|---|---:|---:|
| Mean generation speed | 88.305 tok/s | 91.417 tok/s |
| Mean response latency | 6.885 s | 6.953 s |
| Mean observed GPU VRAM peak | 9.186 GiB | 8.653 GiB |

Both engines remain supported. Thinking mode is disabled by
default for the tested Qwen3 configuration due to its latency
overhead and lower completion reliability.

- [Controlled inference engine comparison](benchmarks/comparisons/ollama-vs-llama.cpp-qwen3-8b.md)
- [Published benchmark dataset](benchmarks/comparisons/data/20261226-qwen3-8b-controlled/README.md)

The next development objective is a local AI coding workbench,
with quality-driven model selection and optional user-approved
escalation to cloud-based models.

## Local AI Coding Workbench Benchmark

The first four-model coding comparison evaluates Python code
repair, isolated execution, automated acceptance testing and
self-correction.

Qwen3 8B was the only tested model to pass all six acceptance
tests after one self-repair attempt.

- [Local AI Coding Workbench](workbench/README.md)
- [Four-model coding comparison](workbench/comparisons/service-health-summary-four-models.md)
- [Five-model coding comparison](workbench/comparisons/service-health-summary-five-models.md)
- [Advanced coding comparison](workbench/comparisons/service-config-validation-five-models.md)
- [Multi-model routing and hybrid repair](workbench/comparisons/service-health-report-hybrid.md)


## Unified Model Evaluation Suite

The project includes a checkpoint-based local evaluation suite
with configurable benchmark profiles, resource-aware execution
and automatic JSON and Markdown reporting.

The unified evaluation pipeline additionally supports:

* Four resource-aware larger language model configurations.
* Isolated single-file and multi-file coding evaluation.
* Explicit source review before Docker acceptance execution.
* Bounded self-repair and cross-model repair routing.
* Persistent benchmark results and repair lineage.
* Separate reporting of live and simulated results.

The pipeline is available through
`python -m workbench.evaluation_pipeline`.

Natural-language quality review and source approval remain
explicit steps. Paid cloud API access is not required.

See [Unified Model Evaluation](docs/UNIFIED_MODEL_EVALUATION.md)
for current capabilities, usage, validation and planned extensions.

## Automatic Model Resource Calibration

The local AI laboratory includes automatic model metadata
collection, resource estimation, bounded diagnostic calibration,
persistent measurement evidence and resource-aware diagnostic routing.

These features are integrated with the Unified Model Evaluation
CLI through explicit resource-check and calibration operations.

See [Automatic Model Resource Calibration](docs/MODEL_RESOURCE_CALIBRATION.md).

---

## Dynamic Model Evaluation

The local evaluation workbench supports measured workload
profiles, resource-aware benchmark admission, qualified offline
token counting, persistent checkpoints and isolated coding
acceptance tests.

The validated Quick workflow completed all four benchmark jobs
with exact prompt token counts across the four evaluated inputs.

The unified reporting module combines benchmark performance,
tokenizer accuracy and coding self-repair outcomes.

- [Dynamic model evaluation architecture and usage](docs/DYNAMIC_MODEL_EVALUATION.md)
- [Unified Qwen3 8B evaluation and self-repair comparison](benchmarks/comparisons/qwen3-8b-unified-evaluation.md)

Validation checkpoint: 573 automated tests passed on
2026-12-29.

## Profile Reporting and Thinking Evaluation

The unified model evaluation suite supports Quick, Standard and
Full profiles with persistent benchmark checkpoints.

- Quick: 4 jobs.
- Standard: 13 jobs.
- Full: 51 planned jobs, including 12 conditional thinking jobs.

Thinking execution requires explicit model capability validation
and a separately measured workload resource profile.

See the [Qwen3 8B thinking comparison](benchmarks/comparisons/qwen3-8b-thinking-full-profile.md).

## Local-First Development Pilot

The first locally generated development module implements
cross-model evaluation report comparison.

The first approved implementation passed 43/43 acceptance
tests and added 40 permanent repository tests.

The second pilot used Devstral Small 2 24B to implement
the cross-model comparison CLI. Local self-repair achieved
17/19, followed by externally assisted hardening to 19/19.

Repository integration added 22 permanent tests, bringing
the complete regression suite to 673 passing tests.

See [Local-First Development Pilot](docs/LOCAL_FIRST_PILOT.md)
for the methodology, results, limitations and next steps.

### Cross-model comparison CLI

Compare existing evaluation reports without generating new responses:

    python -m workbench.evaluation_cross_model_cli --left left.json --right right.json --json-output comparison.json --markdown-output comparison.md

See [Local-First Development Pilot 2](docs/LOCAL_FIRST_PILOT_DEVSTRAL.md)
for the Devstral implementation, acceptance results and limitations.

## Remote AI Workstation

The Linux-to-Windows remote inference workflow was validated
on 2027-01-02 using SSH, SFTP and resource-aware local inference.

Ubuntu provides the interactive workstation while Windows
retains the GPU compute environment.

The remote Qwen3.6 27B pilot passed resource admission,
generation, GPU allocation, context verification and model
unloading checks without cloud API calls.

- [Remote AI Workstation](docs/REMOTE_WORKSTATION.md)
- [Portable AI-PS helper](scripts/ai-ps)
