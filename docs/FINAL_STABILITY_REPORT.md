# VoidAgent stabilization report — 27 November 2026

## Decision

**Not yet production ready under the requested acceptance criteria.** The installed Windows app launches and the repaired chat branch controls pass their tested paths, but physical microphone commands remain unverified, the Defender custom scan has not produced a verified result on this account, and 16 discovered features lack sufficient verification. This report does not count those items as working.

The exact inventory and each feature's expected behavior, observation, next check, and status are in [FEATURE_CHECKLIST.md](FEATURE_CHECKLIST.md). Counting 62 registered agent tools plus 21 application surfaces gives **83 discovered features**: **65 PASS, 0 FAIL, 2 BLOCKED, 16 UNTESTED**. **66 features were tested or directly reproduced** (65 PASS and the prior failed Defender probe); the physical-microphone block has no successful hardware test. Verified feature percentage: **65 / 83 = 78.3%**. The percentage is coverage under this checklist, not a quality score.

## Scope and preservation

- Inspected `D:\VoidAgent` source, existing tests, launchers, logs, running processes, model status, and native screenshots. `D:\Eventy` was not modified or used.
- Preserved the Liquid Void artwork, mascot, glass layout, user conversations, settings, and exact installed Qwen model. No model was downloaded. The existing MinGW toolchain was copied from a path with spaces to `D:\VoidAgent\toolchains\mingw64` (923.6 MiB); this is a copy, not an installer run.
- Consistent SQLite snapshots of both the conversation store and quarantine incident store, settings, and selected source backups are at `D:\VoidAgent\builds\pre-stabilization-2026-11-27`. The database snapshots were taken after the acceptance probes; two source copies (`workspace.py`, `protection.py`) were taken after their initial path edits, so this directory is not a perfect pre-change snapshot. Earlier source snapshots also exist in `D:\VoidAgent\builds\pre-voice-protection-2026-11-27`. Existing project data was retained. Acceptance runs did create isolated fixture files and archived test conversations.

## Repairs and root causes

| Area | Root cause and repair | Verification |
|---|---|---|
| Authenticode | Windows PowerShell returned exit code 0 while failing to load `Microsoft.PowerShell.Security`, yielding an empty signature status. Empty status and stderr now fail closed; PowerShell 7 is tried when present. | Real Python executable returned `NotSigned`; regression test rejects empty status. |
| File paths | Relative scan paths used process cwd; symlink rejection happened after resolution. Relative paths now anchor to the supplied workspace, matched outer quotes are removed, and final symlinks are rejected before resolution. | Spaces, parentheses, Unicode, relative and symlink tests; live quoted absolute-path scan. |
| Quarantine | UI called XOR obfuscation encryption; restore could overwrite a newly created file; the missing `os` import silently skipped permission changes. Claims were corrected, restore now refuses collisions, and API/agent quarantine is limited to workspace or Downloads. | Restore collision and outside-root tests; live outside-root isolate returned 400 and left file intact. |
| Native shutdown | A diagnostic instance tried to delete the main instance's live Qt lock, raising WinError 32. Qt now releases its own lock, and diagnostic instances no longer write the main launcher's restore signals. | Reproduced failure, then reran 48-frame diagnostic to exit code 0; five full native lifecycle cycles exited 0. |
| C compilation | The available GCC lived under a path with spaces; its linker split its own library paths even when `gcc.exe` was invoked via an 8.3 path. `coding_run` now prefers the copied project-local compiler. | Real C compile/run printed `VoidAgent C acceptance`; Python run printed `42`. |
| Video | First-video verification observed autoplay only. An attempt to click YouTube's Play overlay could then race with the overlay disappearing. The action now attempts play, tolerates that transient click failure, and checks advancing media time. | Selected real YouTube URL returned HTTP 200 and playback advanced to 2.17 s; `music_control pause` verified afterward. One external YouTube navigation timeout occurred in an earlier retry. |
| Browser scrolling | The tool returned the requested wheel delta even when the page did not move. It now sets the scrolling element and returns the actual offset and movement state. | Live Wikipedia scroll moved the page; regression test covers the no-movement case at the end of a document. |
| Voice | Ordinary voice commands could route low-confidence ambient transcripts. The UI now rejects recognition confidence below 0.5 for commands, retaining a 0.6 gate for spoken approvals/interruption. Speech synthesis now returns actual stderr on failure. Faster-Whisper loads local files only. | Generated 1.92 s WAV transcribed `Open calculator.` on CUDA at confidence 0.56; SAPI test completed. Physical spoken routing remains pending. |
| Chat editing and regeneration | The old Edit action discarded prior context; Regenerate used the global latest prompt even on an older answer. Both controls now branch from the selected stored message ID, copy only preceding context, and preserve the original transcript. Editing opens the old prompt in the branch composer; regenerating sends the selected answer's own prompt. | Rendered UI exercised both controls on older turns. Regeneration returned `BRANCH_OK` from local Qwen; branch ordering and unchanged original were checked through the live API. The focused storage test also rejects a foreign session's message ID. |
| Test collection | Adding the local MinGW tree caused pytest to collect the toolchain's Python 3.9 standard-library tests. `testpaths = ["tests"]` scopes collection to VoidAgent; the toolchain is ignored by Git. | Final `pytest -q --disable-warnings`: **48 passed, 1 skipped**, 53.69 s. |

Modified source/config/tests: `backend/voidagent/security/analyzer.py`, `backend/voidagent/protection.py`, `backend/voidagent/security/quarantine.py`, `backend/voidagent/memory/store.py`, `backend/voidagent/api/workspace.py`, `backend/voidagent/desktop_app.py`, `backend/voidagent/tools/productivity.py`, `backend/voidagent/tools/browser.py`, `backend/voidagent/tools/registry.py`, `backend/voidagent/voice.py`, `frontend/premium.js`, `frontend/cyber-protection.js`, `frontend/voice-protection.js`, `scripts/verify_upgrade.py`, `tests/test_premium.py`, `tests/test_cyber_assistant.py`, `pyproject.toml`, `.gitignore`. The acceptance script now supplies approvals only for its own test fixture writes and uses a unique fixture directory; it does not bypass the application approval policy.

## Execution evidence

| Workflow | Observed result | Status |
|---|---|---|
| Native launcher | Five complete native launch/minimize/restore/quit cycles through `VoidAgent.cmd --lifecycle-test`: 10.48–11.70 s each, exit 0, restored window true. Normal `Launch VoidAgent.vbs` also started the main app and reported the exact Qwen model ready. | PASS |
| Native visuals | Diagnostic captured 48 QWebEngine frames across Home, Cyber Protection and Browser; zero frames exceeded the near-white threshold, maximum white fraction 0.01. Actual PNG frames were visually inspected. | PASS for bounded sample |
| UI stress | 100 rapid navigation clicks + 100 Cyber tab clicks: zero page errors, no overflow at 1536 or 940 px. Sustained 65.8 s run: 512 clicks over nine pages, 26 resizes, zero page/interaction errors, draft preserved during generation, model completed, no active tasks. | PASS for tested workload |
| Model/chat | Exact installed Qwen streamed a rendered calculator answer `399` with verified tool evidence. Model-driven browser navigate/read returned Wikipedia HTTP 200 and visible page text. | PASS |
| Desktop | Real Calculator window observed after launch; app discovery and visible-window enumeration returned live results. Notepad document creation was not completed. | PASS for Calculator; other workflow UNTESTED |
| Browser | Wikipedia read, screenshot saved (128,817 bytes), second tab opened at example.com, ten search results. First-video final retry observed the selected YouTube watch URL and advancing media time. A later registered-tool pass exercised elements, labeled fill, table extraction, link click, scroll, back, forward, reload, second-tab close, and browser close. One public-page navigation transiently failed between successful retries. | PASS for listed actions |
| Coding/files | Model-generated Python source ran and printed `42`; C source compiled and ran; intentional Python runtime error returned exit 1 and was not claimed successful. ZIP create/extract and file search passed. | PASS for listed actions |
| Security | Quoted path with spaces/parentheses scanned with SHA-256; outside-root quarantine refused with HTTP 400. QR fixture decoded `https://example.com/voidagent-qr-test` without opening it. Cross-origin API request returned 403. | PASS for listed checks |
| Rendered upload controls | PNG selection, preview, removal and PNG drop worked in chat. A harmless `safe (1).txt` drop staged in Cyber Protection and produced a live scan report with SHA-256. Native Explorer drag/drop was not exercised. | PASS for rendered controls |
| Vision | Generated PNG containing `VOID42` was sent as bytes to local Qwen vision; response read `VOID42`. | PASS |
| Voice | Realtek input devices enumerated. Generated speech was transcribed by local Faster-Whisper on CUDA. Windows SAPI returned completed for spoken test phrase. | PASS for these narrow checks |
| Persistence/recovery | Prior UI test conversation still had two messages and `399` after restart. Live cancellation emitted `cancelled` and `/api/tasks` returned no active tasks. | PASS |
| Chat edit/regenerate | Rendered UI branched an older saved user prompt into an editable composer with the right context; an older assistant answer regenerated `BRANCH_OK` from its own prompt. Source transcript remained unchanged; no JavaScript errors. | PASS for branch-based behavior |

Evidence files in `D:\VoidAgent\builds`: `voice-native-flash-check.json`, `voice-native-00.png`, `voice-native-16.png`, `voice-native-32.png`, `voice-native-47.png`, `native-render-after.png`, `stabilization-ui-stress.json`, `stabilization-sustained.json`, `stabilization-performance.json`, `stabilization-vision.json`, `stabilization-chat-branches.json`, `stabilization-upload-ui.json`, `stabilization-browser-tools.json`, `upgrade-acceptance.json`, and `premium-startup.json`. The full suite output was observed in the terminal; no screenshot or model response has been invented.

## Performance observations

| Measure | Observed value | Comparison limit |
|---|---:|---|
| Native entry to ready page | 7.22 s on final measured launch | No controlled before measurement under the same conditions. |
| Local `/api/status`, ten requests | Median 121.1 ms; max 127.4 ms | Includes endpoint's CPU sampling; not pure transport latency. |
| Short model request, first visible token | 8.96 s | Warm model and this one prompt; prompt orchestration time is included. |
| Short model request, completion | 9.00 s | Response `READY`; one visible token event. |
| Ollama-reported generation rate | 35.99 tokens/s; 39 eval tokens | Internal model timing; not end-to-end UI rate. |
| Native process RSS | 1230.8 → 1305.7 MiB over 65.8 s mixed workload | +74.9 MiB includes model/browser/UI allocations; a longer idle plateau is needed to diagnose a leak. |
| GPU at final sample | 1392 MiB / 6141 MiB VRAM; 5% GPU use | Whole-GPU sample, not VoidAgent-only attribution. |
| First-video verified workflow | 25.17 s on successful retry | Third-party search/YouTube latency varies; an earlier navigation timed out. |
| Generated speech recognition | 1.92 s audio transcribed in a 3.77 s process run | Includes model loading; not microphone capture latency. |

No reliable before/after latency or memory comparison was collected. The repaired paths changed correctness; this report does not claim a measured performance improvement.

## Remaining failures, blocks, and untested work

- **Chat branch limitation:** Edit and Regenerate now create a new branch and leave the original transcript unchanged. Editing is not an in-place mutation, and a branch with no messages is not persisted if the user abandons it. The branch labels disclose this behavior. Multi-turn tool execution within branches was not exercised.
- **BLOCKED — Physical microphone commands and spoken approval:** no supervised user speech was available. Settings has an interactive microphone test; use it with the chosen Realtek/Bluetooth input and verify the transcript, routing, and approval behavior. The generated WAV test does not prove capture quality.
- **BLOCKED — Defender custom scan:** the prior benign-file probe on this account returned code 2 / `0x80004005`; the scanner did not claim a clean result. This audit did not obtain a successful live Defender scan. Do not change Windows security settings to force it.
- **UNTESTED — 16 checklist items:** notably native fullscreen transitions, actual Downloads watcher, Notepad typing/document save, terminal execution, full file move/delete flows, some desktop window actions, and conversation-management UI. The rendered attachment and Cyber drop controls passed, but native Explorer drag/drop remains unverified. See the checklist for each item.
- The local API binds loopback and rejects foreign Origin/Host in tested probes, but it has no separate bearer authentication against another local process. Credential handling, dependency vulnerability status, prompt injection across arbitrary websites, long-run memory growth, browser crash recovery, and all voice hardware variants were not fully audited.
- The quarantine and threat-intelligence modules currently store their own data under `D:\VoidAgent\backend\data`, separate from the main conversation database under `D:\VoidAgent\data`. Both databases passed `PRAGMA integrity_check`, but storage consolidation and migration were not attempted; preserve both directories when upgrading.
- Native Qt WebEngine logged GPU context fallback messages, yet the bounded frame sample showed no white flash. Occasional renderer frame gaps above 800 ms occurred in logs. Neither a full compositor compatibility matrix nor a multi-hour native stability run was completed.

## Acceptance and launcher

The requested release gate is **not met** because essential spoken-command verification remains blocked and 16 checklist features remain untested. All remaining checklist items should be exercised before calling the application demonstration ready. The normal launcher is `D:\VoidAgent\Launch VoidAgent.vbs`; it should restore an already running instance. The app was reopened for immediate use after these checks.
