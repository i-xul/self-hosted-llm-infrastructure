# Controlled Inference Engine Comparison

## Ollama vs. llama.cpp — Qwen3 8B

Benchmark date: 2026-12-26

## Objective

Evaluate performance, memory usage, response quality and
generation consistency using identical model weights and
controlled prompt formatting.

## Test Environment

| Item | Value |
|---|---|
| Operating system | Windows 11 |
| GPU | AMD Radeon RX 7800 XT |
| Dedicated GPU memory | 16 GiB |
| Python | 3.13.16 |
| Ollama | 0.40.26 |
| llama.cpp | Build 12130, commit 7e42b95f2 |
| llama.cpp backend | Vulkan |
| Model | Qwen3 8B |
| Quantization | Q4_K_M |
| Context size | 4096 |
| Temperature | 0 |
| Seed | 42 |
| Requested generation limit | 4096 |

## Model Identity

Both inference engines used byte-identical GGUF model files.

SHA256:

`a3de86cd1c132c822487ededd47a324c50491393e6565cd14bafa40d0b8e686f`

The llama.cpp model was copied from the original Ollama model
blob and verified using SHA256.

Both engines received the same deterministically formatted
Qwen3 ChatML prompt within each test configuration.

## Benchmark Methodology

The non-thinking benchmark included ten prompts with four
executions per prompt and inference engine.

The first execution of each prompt was excluded from the
measured performance comparison.

- Total generations: 80
- Measured warm runs: 60
- Completed measured answers: 60
- Measured runs per engine: 30

The thinking benchmark included four reasoning prompts using
the same repetition methodology.

- Total generations: 32
- Measured warm runs: 24
- Completed measured answers: 16
- Incomplete measured answers: 8

## Non-Thinking Performance

| Metric | Ollama | llama.cpp |
|---|---:|---:|
| Mean generation speed (tokens/s) | 88.305 | 91.417 |
| Mean client duration (s) | 6.885 | 6.953 |
| Total generated tokens | 18018 | 18599 |
| Mean generated tokens | 600.600 | 619.967 |
| Completed measured answers | 30/30 | 30/30 |

Direct llama.cpp achieved approximately 3.52% higher
generation throughput.

However, llama.cpp generated approximately 3.22% more tokens
and did not achieve a shorter overall mean response time.

## Resource Usage

| Metric | Ollama | llama.cpp |
|---|---:|---:|
| Mean system RAM peak (GiB) | 23.460 | 24.067 |
| Maximum system RAM peak (GiB) | 24.658 | 25.286 |
| Mean RAM peak delta (GiB) | 0.110 | 0.108 |
| Mean GPU VRAM peak (GiB) | 9.186 | 8.653 |
| Maximum GPU VRAM peak (GiB) | 9.605 | 9.060 |
| Mean GPU VRAM peak delta (GiB) | 0.102 | 0.046 |
| Maximum GPU VRAM peak delta (GiB) | 0.562 | 0.263 |

Resource measurement coverage was 30/30 for both engines.

llama.cpp recorded approximately 5.8% lower mean VRAM peaks.

System RAM measurements represent whole-system usage rather
than isolated inference-process memory consumption.

GPU measurements represent the selected adapter's dedicated
memory usage rather than exclusively model allocations.

## Reasoning Quality

Final-answer correctness was evaluated manually using four
diagnostic reasoning tasks.

Incomplete responses were counted as unsuccessful answers.

| Task | Ollama Off | Ollama On | llama.cpp Off | llama.cpp On |
|---|---:|---:|---:|---:|
| Arithmetic | 3/3 | 3/3 | 3/3 | 3/3 |
| Scheduling logic | 3/3 | 3/3 | 3/3 | 1/3 |
| Constraint evaluation | 3/3 | 3/3 | 3/3 | 3/3 |
| Nginx troubleshooting | 0/3 | 0/3 | 0/3 | 0/3 |
| Total | 9/12 | 9/12 | 9/12 | 7/12 |

Both engines incorrectly described the loopback-bound
application as inaccessible through same-host Nginx proxying
when thinking was disabled.

With thinking enabled, all six measured troubleshooting
responses reached their generation or context limit.

Thinking-enabled constraint responses selected the correct
server but omitted the requested evaluation of the other
three servers. Therefore, final-answer correctness does not
imply complete instruction following.

## Thinking Mode Overhead

| Metric | Engine | Thinking Off | Thinking On |
|---|---|---:|---:|
| Mean generated tokens | Ollama | 320 | 2209.5 |
| Mean generated tokens | llama.cpp | 316.9 | 2301.75 |
| Mean client duration (s) | Ollama | 3.635 | 26.345 |
| Mean client duration (s) | llama.cpp | 3.638 | 26.780 |
| Completed answers | Ollama | 12/12 | 9/12 |
| Completed answers | llama.cpp | 12/12 | 7/12 |

These comparisons use the same four reasoning prompts.

Thinking mode substantially increased latency and reduced
completion reliability without improving observed final-answer
correctness.

## Architecture

Ollama reported a llamacpp runner with 100% GPU allocation.

This comparison therefore evaluates the managed Ollama
implementation against a separately deployed llama.cpp server,
rather than two entirely independent inference technologies.

## Recommendations

- Retain Ollama for general-purpose inference and model
  management.
- Retain direct llama.cpp for controlled inference experiments
  and explicit backend configuration.
- Disable Qwen3 8B thinking mode by default under the tested
  configuration.
- Prioritize response correctness and instruction following
  over token generation speed when evaluating coding assistants.
- Evaluate larger and coding-specialized models separately.

## Limitations

- Only one model and quantization were tested.
- The reasoning test set is small and diagnostic rather than
  comprehensive.
- Engines were benchmarked sequentially.
- GPU backend implementations and cache behavior may differ.
- Matching requested parameters does not guarantee identical
  internal execution.
- Resource measurements include other system activity.
- Cold-start performance was excluded from the warm comparison.
- A larger context or generation budget could alter thinking
  mode results.
- Real-world coding capability requires separate evaluation
  using repositories and automated acceptance tests.

## Conclusion

Direct llama.cpp demonstrated a modest generation throughput
advantage and lower measured VRAM usage.

Ollama remained competitive in end-to-end response latency
and demonstrated better response repeatability in the
non-thinking reasoning tests.

Neither engine corrected the underlying technical reasoning
failure of Qwen3 8B.

Both inference engines remain valuable components of the
self-hosted AI laboratory.

The next development objective is a local AI coding workbench
that evaluates practical software development tasks, with
optional controlled escalation to cloud-based models.


## Published Benchmark Dataset

The accompanying dataset includes all 112 executions,
including warm-up runs and incomplete responses.

It contains per-run metrics, aggregate CSV reports and
manual reasoning review material.

See the [benchmark dataset](data/20261226-qwen3-8b-controlled/README.md).
