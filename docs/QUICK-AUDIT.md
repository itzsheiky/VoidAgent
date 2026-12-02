# VoidAgent quick audit — 27 November 2026

Scope: current running Windows build in `D:\VoidAgent`, API at `127.0.0.1:8765`. Bounded smoke check, not Phase 7–10 certification. No source, model, port, or other project was changed. Temporary chat sessions and task rows were removed after testing.

## Results

| Check | Result | Evidence |
|---|---|---|
| Existing tests | PASS | `.venv\Scripts\python.exe -m pytest -q`: 19 passed, 1 skipped, 0.58 s. |
| Bind and live API | PASS | Listener on `127.0.0.1:8765`; `GET /` 200, 12,116 bytes, 122 ms first PowerShell request. |
| Live UI and quick stress | PASS within scope | Edge Playwright: ready in 238 ms; 50 rapid switches among five views, zero page errors, slowest switch call 327.7 ms; no horizontal overflow at 1280×720 or 390×844. Final page Brain Center. |
| Real Ollama short reply | PASS, slow | Smart-mode reply `audit ready` completed in 29,760 ms, including an observed queued event. This is end-to-end latency, not model load or first-token time. |
| Real tool calls | PASS | Three calculator calls verified 26, 34, 38 in 42, 35, 47 ms end to end. |
| Cancellation | PASS | Cancel request 200; stream emitted `cancelled`; `/api/tasks` showed zero active tasks afterward. |
| Origin, host, traversal, validation | PASS for probes | Foreign Origin GET and POST 403; untrusted Host 403; `/api/files?path=..%2F..%2FWindows` 400; empty chat prompt 422. |
| Permissions/shell | PARTIAL | Source inspection: consequential tools require approval; terminal uses a workspace working directory, limited environment, subprocess timeout and cancellation. Live shell execution/approval was not attempted. |
| XSS/credentials | PARTIAL | Source inspection: Markdown and code content pass through `escapeHTML`; links restricted to HTTP(S). Memory-store rejects secret-like terms. No browser exploit payload or credential-at-rest audit was run. |
| Runtime footprint | PARTIAL | API process PID 31120 sampled at 107.3 MiB RSS, 148 threads, 49.1 cumulative CPU seconds. This excludes WebEngine and Ollama process trees. Five `/api/tasks` reads: 115, 3, 6, 1, 1 ms. |
| Launcher | PARTIAL | `Launch VoidAgent.vbs` points to `.venv\Scripts\pythonw.exe -m voidagent.desktop_app`; `Start VoidAgent.cmd` calls `scripts\launch-windows.ps1`. Already-running UI was tested; launcher was not restarted to avoid disrupting it. |

## Findings and limits

1. **Latency observation:** the model reply took 29.8 s and reported queueing. Another security probe had opened a request before it; this timing cannot isolate model performance. A quiet-run first-token and token-rate measurement remains needed.
2. **Security coverage gap:** origin checks apply to `/api/` paths and reject a supplied foreign Origin. Browser-based CSRF, XSS payloads, secret storage, redaction, dependency vulnerability scanning, prompt injection, and database integrity were not fully exercised. No vulnerability is claimed from these gaps.
3. **Regression coverage gap:** stale screenshot/flicker, regenerate, conversation switch during streaming, restart/persistence, native titlebar, full responsive matrix, and long-run growth were not tested. No claim of full Phase 7–10 completion.
4. **Skipped test:** one existing pytest case skipped; its reason was not independently inspected in this pass.

Commands used: `Get-NetTCPConnection -LocalPort 8765`, `Invoke-WebRequest`/`Invoke-RestMethod` against the local API, `.venv\Scripts\python.exe -m pytest -q`, temporary Playwright and httpx audit scripts in `builds` (removed after execution), and source inspection with `rg`/`Get-Content`.

Launch path: `D:\VoidAgent\Launch VoidAgent.vbs` (or `D:\VoidAgent\Start VoidAgent.cmd`).
