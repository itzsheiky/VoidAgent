# VoidAgent 0.3 — Obsidian Glass interface

This upgrade continues the existing Windows application and preserves its model, tool registry and permissions. The pre-change source is retained under `builds/pre-premium-ui`. Eventy was not changed.

## What changed

- Replaced the crowded dashboard appearance with an obsidian/charcoal conversational layout, restrained violet accents, smaller controls, consistent typography and a floating glass composer.
- Added a frameless native Windows title bar with system move/edge-resize handling, compact mode, minimize, maximize/restore, close-to-tray and always-on-top. Rounded corners and Windows 11 backdrop attributes are requested through DWM. Opaque charcoal surfaces remain the fallback; accepted backdrop flags do not guarantee visible Mica through every WebEngine surface.
- Added searchable SQLite-backed conversation history, pins, titles derived from actual first prompts, and conversation restore. Edit opens a fresh conversation draft so existing history is preserved. Regenerate repeats the selected conversation's latest user request.
- Added safe Markdown rendering for paragraphs, headings, lists, quotes, inline code, emphasis, links and fenced code with basic local syntax highlighting and copy controls. Raw HTML is escaped. This is not a full CommonMark implementation; tables and complex nested Markdown remain limited.
- Added a collapsible Activity panel that separates model prose from actual tool status, evidence, errors, duration, permission requests, raw output and recovery records. Failed/unverified steps remain visible. Model responses are not independent proof of execution.
- Added image drag/drop and attachment preview/removal, an expanding multiline composer, installed-model selection, actual Ollama prompt-token readings and Stop controls. The context indicator reports prompt tokens from the latest model response; it is not an exact preflight tokenizer.
- Added multiple in-memory source tabs, a file explorer, editable code, local syntax preview, original/current change preview, Save, Build & run and approved terminal access. Change preview compares original/current file contents; it is not a full Git-aware diff/merge editor. Unsaved editor tabs are not persisted across app restarts.
- Added five themes: Obsidian Glass, Pure Black, Frosted Silver, Midnight Violet and Minimal Light. Preferences include opacity, accent, font size, density, animation intensity, sidebar visibility and WebEngine hardware acceleration. Acceleration changes apply after restart and do not disable Ollama GPU inference.
- Refined the original mascot with subdued glass-like surfaces, eye tracking, blinking and breathing. These cosmetic motions do not imply an operation. Task states continue to follow real execution events. Read-aloud state is connected to the existing Windows speech endpoint; microphone recognition remains unavailable, so no decorative microphone button was added.
- Retained the skippable lightweight intro and updated its text to “VoidAgent — Intelligence in Motion.” Reduced motion and zero animation intensity suppress decorative motion.
- Refined game detection, memory, system readings and activity history into readable views using actual backend data.

## Launch

Use the existing Desktop or Start Menu **VoidAgent** shortcut, `Launch VoidAgent.vbs` or `Start VoidAgent.cmd`. Launchers now request a visible native window. There is no need to open a browser or terminal. The app reuses the installed exact Qwen model on VoidAgent's dedicated port 11436. No model or dependency was downloaded for this UI upgrade.

Ctrl+L focuses the composer, F11 toggles fullscreen, Ctrl+Q quits, and Escape cancels an active task. The native tray menu restores the window and toggles the desktop companion. The sidebar and Activity panel have independent visibility controls.

## Acceptance evidence

All integration checks used the existing real application, installed model or live tool implementations. No mock result was displayed as an execution result.

| Check | Observed result |
|---|---|
| Native app and 14 major views | Native page readiness, screenshots and real model/tool calculation recorded in `builds/premium-native-acceptance.json` and `builds/premium-screens/` |
| Screenshot inspection | Reviewed native view captures plus the updated view contact sheet `builds/premium-reviewed-interfaces.png`; detailed rendered screenshots in `builds/premium-ui-checks/` |
| Native title bar and DPI | Maximize/restore, compact, always-on-top toggle, minimize-to-tray, close-to-tray and restore passed at device pixel ratio 1.25 (`premium-lifecycle.json`) |
| Real model/tool execution | Exact Qwen model called calculator; verified 29 × 31 = 899, with actual evidence in Activity |
| Chat streaming/history | Real model response streamed; persisted conversation search, pin, unpin and restore passed (`premium-ui-acceptance.json`) |
| Coding UI | Saved a new acceptance Python file, read disk contents, approved its execution and observed stdout 63 |
| Markdown safety | Fenced code rendered; injected raw HTML remained escaped. No script/image element was created by the renderer test |
| Browser and app | Real Wikipedia navigation/read and Calculator launch passed (`premium-tool-acceptance.json`) |
| Failure handling | Missing application failed honestly. Media on a page without a player remained Unverified, not successful |
| Music | Control implementations retained. Successful YouTube playback remains unverified from the earlier bounded live attempt. The new UI does not claim playback merely because a page opened |
| Cancellation | Stop button cancelled an approved terminal sleep (`premium-interactions.json`) |
| Appearance/attachments | Light theme applied and survived reload; original theme restored. Image attachment preview and removal passed |
| Compact layout | 780 × 600 rendered viewport fit without horizontal overflow |
| Regression suite | 17 passed, 1 skipped; skipped test requires Windows symlink privilege. JavaScript and Python syntax checks passed |
| Latency sample | Actual model request first visible token 5.558 s, completion 6.064 s, 52.66 generated tokens/s; model load contributed 3.651 s (`premium-latency.json`). This single cold-load sample is not a latency guarantee |
| Native startup/memory | Final launch measurements are written to `builds/premium-startup.json`: Python entry-to-page-ready time and native/child RSS, excluding Ollama. Native import time is included; Windows process creation overhead is not |
| Isolation | VoidAgent retains 8765/11436. Existing 11434/11435 listeners were not stopped or reconfigured |

Qt parent-window grabs initially omitted the accelerated WebEngine surface. Acceptance captures now explicitly capture the rendered view after restoring the native window. Native window controls are independently checked by their actual state changes. Windows accepted rounded-corner and backdrop attribute requests; screenshots do not establish that all surfaces are transparent.

## Remaining limits

- This remains a project-environment packaged launcher, not a signed self-contained installer. Windows native title-bar chrome uses a dark fallback even when a light content theme is selected.
- Music playback, C/C++ compilation on this machine's space-containing MinGW path, full autonomous debugging, voice recognition/wake word, external API providers, credential vault, advanced document adapters and existing browser-session attachment retain their previously documented limitations. See `UPGRADE-2026-11-26.md`.
- Successful native resize/compact checks and 125% scaling do not constitute acceptance on every monitor, GPU driver or DPI combination.
- Syntax highlighting and Markdown are deliberately lightweight. There is no language server, breakpoint debugger, rich-text document editor or full source-control diff system.
- Attachments currently accept one PNG/JPEG up to 6 MB. Unsupported file types are rejected with an explanatory message. Uploaded image contents are not written into conversation history.
- Conversation search uses auto titles derived from prompts. Titles are not generated by a separate model call. History is local plaintext SQLite and should not be used as a credentials vault.
- Terminal execution still requires approval; its working directory is not an OS security sandbox. A cancelled task can already have completed earlier steps; Activity preserves those results.
- Animation/browser rendering and model inference remain separate. This is a bounded acceptance run, not long-duration production certification.

Native implementation follows [Qt system move/resize guidance](https://doc.qt.io/qtforpython-6/PySide6/QtGui/QWindow.html) and [Microsoft DWM attributes](https://learn.microsoft.com/en-us/windows/win32/api/dwmapi/ne-dwmapi-dwmwindowattribute).
