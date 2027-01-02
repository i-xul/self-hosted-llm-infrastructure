
# Remote AI Workstation

Validation date: 2027-01-02.

## Objective

Separate interactive development from local AI inference.
The Linux workstation handles user interaction and remote
administration. The Windows workstation retains responsibility
for model storage, resource admission and GPU inference.

## Architecture

    Ubuntu Desktop
        |
        | SSH / SFTP over a trusted private LAN
        |
    Windows 11 compute node
        |
        | PowerShell / Python / Coding Workbench
        |
    Resource Admission
        |
        | Local HTTP API
        |
    Ollama with llama.cpp runner
        |
    AMD Radeon RX 7800 XT

The remote execution path does not require exposing a new
Ollama API endpoint to the Linux workstation.

The existing browser-based Open WebUI architecture remains
independent from the SSH execution workflow.

## Responsibilities

### Linux workstation

- Interactive development and administration.
- Terminal-based remote execution.
- Browser-based development tools.
- Git and editor workflows.
- SSH and SFTP client operations.

Dedicated remote editor integration remains optional and
has not yet been independently validated.

### Windows compute node

- Ollama and local model storage.
- GPU-accelerated inference.
- Python and PowerShell execution.
- Coding Workbench resource admission.
- Benchmark execution and reporting.
- Docker-based acceptance testing when available.

## SSH security

The validated deployment uses Windows OpenSSH Server.

Security controls include:

- Public-key authentication.
- Password authentication disabled.
- Empty passwords prohibited.
- Strict SSH host-key verification on the client.
- SSH agent forwarding disabled.
- Private-network firewall restrictions.
- No intentional public internet exposure.

Existing authorized keys were preserved during hardening.

The Windows OpenSSH firewall rule was restricted to the
trusted private LAN. Other firewall rules must be reviewed
separately before claiming complete network isolation.

Administrative SSH access is privileged access. The shared
Windows administrators authorized-keys configuration must
be considered when managing accounts and keys.

Existing emergency access from other devices must be
validated separately.

TCP forwarding remains available for explicitly approved
private-network workflows.

## Client configuration

Install the required Linux client tools:

    sudo apt install openssh-client

Configure an SSH alias in the client SSH configuration.
Replace the example hostname and username with deployment
specific values.

    Host ai-server
        HostName windows-ai-host.example
        User windows-user
        Port 22
        IdentityFile ~/.ssh/id_ed25519
        IdentitiesOnly yes
        PubkeyAuthentication yes
        PasswordAuthentication no
        KbdInteractiveAuthentication no
        StrictHostKeyChecking yes
        ForwardAgent no
        ServerAliveInterval 30
        ServerAliveCountMax 3
        ConnectTimeout 10

Verify the Windows host-key fingerprint through a trusted
independent channel before establishing the first connection.

Use a stable hostname or DHCP reservation for the compute node.

Verify the SSH connection:

    ssh ai-server whoami

Verify the SFTP home directory:

    printf 'pwd\n' | sftp -q -b - ai-server

## AI-PS remote execution

The repository includes a reusable Bash helper:

[scripts/ai-ps](../scripts/ai-ps)

The helper transfers a temporary UTF-8 PowerShell script
through SFTP, executes it using Windows PowerShell and
returns its output and exit status to the Linux client.

This avoids Windows command-line length restrictions
associated with Base64-encoded PowerShell commands.

The temporary script uses a unique filename and is removed
after normal execution or a handled failure.

Unexpected network loss or forced termination may prevent
remote cleanup.

### Installation

From a Linux checkout of the repository:

    mkdir -p "$HOME/.local/bin"
    install -m 700 scripts/ai-ps "$HOME/.local/bin/ai-ps"

Ensure that the installation directory is included in PATH.

Configure the SSH alias and Windows SFTP home directory:

    export AI_PS_HOST=ai-server
    export AI_PS_WINDOWS_HOME='C:/Users/windows-user'

The configured Windows home directory must correspond to
the initial SFTP working directory.

### Example

    ai-ps <<'POWERSHELL'
    [Console]::WriteLine("REMOTE_EXECUTION_PASS")
    exit 0
    POWERSHELL

For longer scripts:

    ai-ps < example.ps1

The helper does not bypass Windows PowerShell execution
policy or modify Windows security settings.

Only execute trusted PowerShell scripts.

## Resource admission

Remote execution does not authorize inference automatically.

The validated inference pilot performed an explicit resource
admission check immediately before a bounded local Ollama
generation request.

Unknown models without measured production resource profiles
remain blocked.

The existing admission policy was not modified.

The alternative resource-budget calculation remained in
shadow mode and was not used to authorize inference.

The remote pilot did not exercise the complete tokenizer,
workload admission and coding acceptance pipeline.

Concurrent inference from other clients must be avoided
during this manually coordinated workflow.

## Validation results

### AI-PS deployment acceptance

The deployed AI-PS v2.1 implementation passed:

- SFTP home-directory verification.
- Remote PowerShell execution.
- Remote exit-code propagation.
- Large-script execution.
- UTF-8 output verification.
- Temporary-file cleanup.

The portable repository implementation was independently
validated on 2027-01-02. The existing deployed AI-PS v2.1
installation was preserved without modification.

### Portable AI-PS acceptance

Validation date: 2027-01-02.

| Acceptance criterion | Result |
|---|---|
| Bash syntax | PASS |
| Known personal configuration check | PASS |
| Missing Windows home rejection | PASS |
| Invalid SSH alias rejection | PASS |
| Relative Windows home rejection | PASS |
| Parent directory traversal rejection | PASS |
| SFTP home mismatch rejection | PASS |
| Remote PowerShell execution | PASS |
| Exit code 17 propagation | PASS |
| Large-script execution (60,049 bytes) | PASS |
| UTF-8 output | PASS |
| Remote temporary-file cleanup | PASS |
| Existing installation integrity | PASS |
| Repository validation | PASS |

The final acceptance marker was:

    PORTABLE_AI_PS_ACCEPTANCE_PASS

The acceptance harness runs explicitly under Bash to avoid
shell-specific differences when invoked from Zsh.

No model inference was performed during helper acceptance.

### Remote inference pilot

| Parameter | Result |
|---|---|
| Date | 2027-01-02 |
| Ollama version | 0.40.26 |
| Model | qwen3.6:27b-q4_K_M |
| Parameters | 27.8B |
| Quantization | Q4_K_M |
| Runner | llama.cpp |
| Requested context | 4096 |
| Verified context | 4096 |
| Generation limit | 128 tokens |
| Thinking requested | Disabled |
| Temperature | 0 |
| Seed | 42 |
| Prompt tokens | 30 |
| Generated tokens | 61 |
| Generation speed | 9.07 tok/s |
| Generation duration | 6.728 s |
| Model loading duration | 200.406 s |
| Total wall time | 207.686 s |
| Completion reason | stop |
| GPU model allocation | 14.164 GiB |
| GPU allocation fraction | 88.18% |
| Available RAM before inference | 16.002 GiB |
| Required available RAM | 9.470 GiB |
| Admission RAM margin | 6.531 GiB |
| Available RAM after unload | 19.200 GiB |
| Active models after unload | 0 |
| Inference requests | 1 |
| Cloud API requests | 0 |
| Resource policy modified | No |

All seven inference acceptance criteria passed.

The final acceptance marker was:

    REMOTE_INFERENCE_PILOT_PASS

GPU allocation is not equivalent to the fraction of all
inference operations executed on the GPU.

## Known limitations

- Windows GPU counter coverage remains partial.
- The pilot did not measure peak resource consumption.
- The resource check is not an exclusive inference lock.
- Full guarded Coding Workbench execution over SSH remains
  to be validated.
- Docker availability requires separate verification.
- Direct Ollama clients do not automatically use Workbench
  resource admission.
- Existing Ollama and Docker firewall rules require a
  separate security review.
- Emergency SSH access from additional devices has not
  been independently validated.
- Abrupt network-loss recovery has not been tested.
- The portable helper requires an ASCII Windows home path
  without spaces or unsupported special characters.
- The configured Windows home must match the initial SFTP
  working directory.
- The portable helper requires Bash and standard Linux
  utilities, including the Linux kernel UUID interface.
- The portable helper has been validated on Ubuntu;
  other client platforms have not been qualified.
- The model-loading duration was substantially longer than
  generation duration.

Model storage currently uses an HDD. Storage throughput may
contribute to loading latency, but this has not been isolated
through controlled benchmarking.

A future NVMe storage upgrade may be evaluated separately.

## Next steps

- Extend context-specific resource calibration.
- Improve evidence-based resource admission.
- Continue the Qwen3-Coder local-first development pilot.
- Validate the complete guarded coding workflow remotely.
- Evaluate remote editor integration when appropriate.

No autonomous commits, pushes or production changes are
authorized by this remote execution architecture.
