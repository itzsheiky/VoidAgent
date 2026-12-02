# VoidAgent — Liquid Void desktop

VoidAgent is a local Windows desktop agent with a real Ollama model, verified tool execution, browser and bounded desktop adapters, persistent memory, an approval-gated terminal, a research subsystem, and a loopback-only streaming web UI.

For the voice and protection upgrade, test evidence, backup and remaining limitations, see [Voice and Protection](docs/VOICE-PROTECTION-2026-11-27.md). The original Liquid Void design is documented in [Liquid Void](docs/LIQUID-VOID.md).

## Current environment

- Current test machine: 16 GB RAM and an NVIDIA RTX 4050 Laptop GPU with 6 GB VRAM.
- VoidAgent's isolated Ollama endpoint is `http://127.0.0.1:11436`; its model store is `D:\VoidAgent\models`. Existing Ollama endpoints on ports 11434 and 11435 are not managed by VoidAgent.
- Exact default model `fredrezones55/Qwen3.5-Uncensored-HauhauCS-Aggressive:4b` is installed in the project model store. The native app checks it locally and does not download a missing model or switch models automatically. The legacy CLI still offers its explicit model setup flow.
- The Windows Ollama service reports the Qwen model as Q4_K_M, with 4.5B parameters and a reported 262,144-token model context. VoidAgent defaults to 4,096 context, 99 requested GPU layers, a single loaded model, one parallel inference, and up to 12 bounded agent actions per task.
- Python 3.12 and 3.14 runtimes are present. The project targets Python 3.12.

## Run on Windows

Double-click `Launch VoidAgent.vbs`, `Start VoidAgent.cmd`, or the VoidAgent Desktop/Start Menu shortcut for the native application with its tray menu. The native app starts/reuses the backend automatically. Restart an already running instance to load backend changes. Microphone modes are opt-in under Settings; the Voice button is available on every page.

For the legacy CLI:

Install Python 3.12, then use `powershell -ExecutionPolicy Bypass -File .\scripts\run-windows.ps1`. The launcher creates `.venv` on D:, installs the API/browser/desktop dependencies, and starts the CLI. Start the GUI with `powershell -ExecutionPolicy Bypass -File .\scripts\run-ui-windows.ps1`.

## Run on Linux

Install Python 3.12, pip, and Ollama. Set `VOIDAGENT_HOME` and `VOIDAGENT_WORKSPACE` to user-owned paths, then run `bash scripts/run-linux.sh`; this installs optional dependencies and Chromium under the project directory. Start the GUI with `bash scripts/run-ui-linux.sh`.

The app provides calculator, workspace-bounded file management, recoverable single-file deletion, SQLite memory search/store, system info, real browser search/navigation/read/tabs/screenshots, public source comparison, and allowlisted desktop window/app tools. Terminal commands, browser clicks/form fills, text entry, screenshot capture, app closing, and destructive file operations require a live approval. Windows UI Automation is used on Windows; Linux window control is limited to supported X11 tools, and Wayland limitations are reported.

## Project layout

- `backend/voidagent/`: CLI/UI API, managed Ollama provider/service, intent guard, structured JSON fallback, verifier, tools, policy, SQLite memory/history.
- `models/`: the exact Qwen model's Ollama manifest and content-addressed blobs, stored on D: and ignored by Git.
- `browsers/`: optional Playwright browser installation, on D: and ignored by Git.
- `workspace/`: the only authorized filesystem root for agent file tools.
- `data/`: SQLite database (ignored by Git).
- `tests/`: unit and integration checks.
- `docs/`: architecture, security and platform notes.

## Development

Run unit checks with `.venv\Scripts\python.exe -m pytest` on Windows or `.venv/bin/python -m pytest` on Linux. The web UI streams responses, tool status, model timings, and approval requests; it binds only to `127.0.0.1`. PNG/JPEG input and one-frame screen/window capture use the installed Qwen vision capability. Windows speech recognition supports push to talk, a "Void" wake phrase mode, and opt-in continuous listening, with low-confidence rejection. Real spoken-command accuracy and speech interruption during TTS still need a supervised microphone check. External providers and a signed standalone installer remain unfinished. Windows is the supported target for this upgrade; Linux scripts have not been revalidated.
