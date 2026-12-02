# VoidAgent 0.4 — Project Liquid Void

Delivered on 27 November 2026 (Asia/Calcutta). Double-click `D:\VoidAgent\Launch VoidAgent.vbs` or `Start VoidAgent.cmd`.

## What changed

Rebuilt the presentation around the supplied Cosmic AI Command Center reference: original cosmic environment and alpha mascot, floating sidebar, real telemetry, six action cards, glass composer, actual recent conversations, startup sequence and coordinated workspace materials. Chat and all 12 specialist pages use the existing asynchronous agent API and live approvals. They display designed data views and explicit empty/error states instead of raw JSON as their default interface.

Browser, Research, Music, Gaming, Coding, Files, Memory, Brain, Tasks, Monitor, Logs and Settings are accessible through the sidebar (Browser/Research/Coding are grouped under Agents). Conversations can be searched, pinned, renamed, exported, archived and restored. Memory deletion requires approval and retains a recoverable SQLite copy. The task ledger persists real execution states and durations; historical logs export execution metadata.

The exact model remains `fredrezones55/Qwen3.5-Uncensored-HauhauCS-Aggressive:4b`, at VoidAgent's isolated `http://127.0.0.1:11436`. No model or dependency was downloaded for this redesign. Default context remains 4096; GPU layers requested remain 99. No fallback model is selected on failure. Eventy files, services and its 11435 listener were not changed. The unrelated 11434 service was not managed.

## Rendering and original assets

The existing native PySide6 window hosts Qt WebEngine. Retaining that accelerated presentation surface allowed the design to be reconstructed without migrating the working backend to QML or adding Electron. Native titlebar/tray/window controls remain in the Python shell.

- `frontend/liquid.css`: reusable panel, button, card, input, sidebar, dialog, dropdown, tooltip, navigation and status materials; theme tokens and responsive layouts.
- `frontend/liquid-icons.js`: consistent original SVG line icons.
- `frontend/liquid.js`: presentation state, telemetry, mascot, motion, transport integration and conversation actions.
- `frontend/liquid-pages.js`: data-driven workspace views.
- `frontend/assets/liquid-cosmos.png`: separate decorative environment.
- `frontend/assets/liquid-mascot.png`: isolated transparent character and pedestal.
- `docs/liquid-asset-prompts.json`: exact prompts and provenance, generated with built-in `image_gen` using the supplied image as a visual reference.

Glass uses genuine CSS backdrop sampling/blur with layered gradients, directional edge highlights, inner reflections and contact shadows. Refraction/Fresnel effects are visual approximations; there is no custom GLSL shader or QML scene graph implementation. Controls are real DOM components over separate artwork, not invisible regions over a dashboard screenshot.

The mascot combines original alpha artwork with CSS floating, tilt, blink overlays, drag positioning and state-driven motion/reactions. It is not a fully articulated 3D rig; its ring and limbs are baked into the artwork. The desktop companion uses the same artwork. Visibility, scale, opacity and reduced motion remain configurable. Background effects dim on text-heavy pages and pause when the document is hidden. Telemetry polls every eight seconds with overlapping requests prevented. FPS means measured animation-frame callback rate, not GPU frame-time benchmarking.

## Evidence and measured results

| Check | Observed result | Evidence |
|---|---|---|
| Regression suite | 19 passed, 1 skipped (Windows symlink permission), 0.63 s | `tests/`, including `tests/test_liquid.py` |
| Actual requested Qwen model | Called calculator, verified `37 * 19 = 703`; task 6.222 s | `builds/liquid-ui-acceptance.json`, `chat-verified.png` |
| Coding Studio | Saved a real Python file through UI, approved execution, real output `72` | same report; source retained in `workspace/liquid-acceptance/` |
| Browser history controls | Real back to example.com, forward to example.org, reload; each verified | `builds/liquid-final-checks.json` |
| Responsive Home | 1280×720, 1536×960, 1920×1080, 2560×1440; no horizontal overflow | four `home-WIDTHxHEIGHT.png` screenshots |
| JavaScript errors | None in the acceptance runs | both UI reports |
| Native Qt rendering | Startup plus every major page captured, all 14 views ready, device scale 1.25 | `builds/liquid-native-acceptance.json` |
| Native frame callback samples | Home screenshot 60 FPS; final runtime sample 56 FPS; a transition screenshot 43 FPS | native screenshots/report |
| Final visual corrections | Existing chat hides empty panel; workspaces hide composer; six theme choices applied | `builds/liquid-final-checks.json` (9.749 s) |

Screenshots are in `builds/liquid-native-screens` (actual Qt WebEngine widget) and `builds/liquid-ui-screens` (Edge-based UI interaction and reference-resolution captures). The native widget captures exclude the external native titlebar; its buttons are not absent from the application. Reviewed all major workspace screenshots and corrected assets, recent-session SQL, chat empty state, toolbar icons, whitespace and high-DPI scrollbar styling. Earlier exploratory images are retained and are not acceptance evidence.

These samples show the app can approach the 60 FPS target; they do not establish a locked 60 FPS across all workloads. Early headless startup samples were 11 FPS and warmed samples reached 144 callbacks/s. System Monitor's process RSS measures the Python/backend process only, not the aggregate WebEngine process tree. Qwen's existing GPU configuration was retained; this UI delivery does not claim a new sustained GPU benchmark.

The optional Windows computer-use helper failed its final independent window-state inspection twice with an owner-identity mismatch (the reported owner strings were identical). Native screenshots came from the application's Qt capture harness instead. Native interaction behavior was retained; this final redesign did not independently re-certify every titlebar interaction through that helper.

## Preservation and recovery

`builds/pre-liquid-void/` contains the previous frontend, backend, scripts, project metadata, `preferences-backup.json`, and a consistent `conversations-backup.sqlite3`. Existing SQLite messages and memories remain in place. Metadata migrations add optional conversation titles/archive state, `ui_tasks`, and `memory_trash` without replacing message history. Liquid Void is now the selected default theme; other saved preferences remain.

To roll back, quit VoidAgent from its tray, restore the presentation/source files from that backup, then launch normally. Keep the live database unless deliberately restoring the older database snapshot, which would discard later conversations. Deleted memory values remain in `memory_trash`; there is no one-click restore UI yet.

## Remaining limitations

- This is a substantial working redesign, not completion of every requested premium feature. QML/shader migration, signed installer and exhaustive accessibility certification remain unfinished.
- Microphone recognition and wake word are unavailable and disabled. Windows read-aloud exists; this pass did not independently verify audible output.
- Browser music controls require a real HTML media element. YouTube playback has previously failed player initialization; login, ads and autoplay restrictions remain possible. No reliable playback guarantee, queue, recent-track tracking, album artwork fetching or audio-reactive visualization is claimed.
- Game entries are identified as detected launcher/Start Apps entries. They are not proof of a complete installed game. Launch verification remains process/window-based. Custom executable configuration, artwork and persistent play history are unfinished.
- Coding uses a multi-tab text editor with line numbers, find/replace, syntax-highlighted preview and a before/after preview. It is not a full IDE: semantic completion, debugger and rich in-editor syntax rendering remain unfinished. Python execution passed. The existing MinGW installation still has a linker/path problem; successful C/C++ execution is not claimed.
- Chat supports the existing Markdown/code renderer; advanced Markdown tables and mathematical typesetting are incomplete. Editing starts a new conversation with the selected prompt. Archive/restore is provided instead of permanent conversation deletion.
- Browser and Research show actual accessed data and sources. The research synthesis/evidence layout is basic; no search results are invented when a request fails. External browser content remains untrusted.
- Memory cards show only stored keys, values, source and update times. Creation dates/categories are not recorded and are not invented. Search is limited to the newest 200 matching memories.
- Task cancellation, real statuses and tool history are available. Safe historical retry is unfinished. Historical logs retain metadata, not full stdout/error bodies; current-session evidence remains expandable in Activity.
- CPU temperature is unavailable on this machine. Other unavailable metrics are labeled. A single early CPU graph sample cannot form a line. Media state refresh is explicit; progress is a sampled observed position rather than an invented continuous clock.
- Six selectable themes and material settings are implemented; Liquid Void received the detailed visual review. The other themes have basic application checks, not equivalent visual acceptance. Blur/reflection adjustments do not dynamically rewrite every fixed material layer. Font size affects body/chat; some compact interface labels use fixed sizes.
- Linux launch scripts and backend portability are retained, but this redesign was validated on Windows only. Wayland automation and Windows-only read-aloud remain platform-limited.

High-risk/destructive tools still require live approval and workspace checks. No credential fields or secret values were added to the new UI or screenshot reports.
