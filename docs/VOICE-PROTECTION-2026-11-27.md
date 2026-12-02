# Voice and Cyber Protection upgrade — 27 November 2026

## Launch

Quit an already running VoidAgent from its tray, then double-click `D:\VoidAgent\Launch VoidAgent.vbs` or `D:\VoidAgent\Start VoidAgent.cmd`. The native app reuses its isolated Ollama service and local data. Existing running processes do not hot-reload backend Python changes.

## Delivered

- Liquid Void artwork and mascot remain. The dedicated Music Center navigation, page and quick action were removed. Browser video search now opens the first relevant visible DuckDuckGo video result with a real YouTube watch URL, then reports the observed page title, direct URL and whether playback time advanced. Browser play, pause, resume and mute controls remain.
- A Voice button is available on every page. Settings provides push to talk, repeated Windows dictation listening behind a “Void” wake phrase, and opt-in continuous listening. Low-confidence recognition is rejected. All modes use the existing chat/tool dispatcher and its verification records. Voice approvals speak a summary of the proposed action and require a sufficiently confident, exact “approve” response; silence and other words deny. The microphone can stop a task or listening, and an exact “stop speaking” can interrupt spoken output while continuous listening is active.
- A one-frame primary screen or explicitly selected visible window can be sent to the local vision model. A capture banner appears; the frame is not saved. Uploaded PNG/JPEG images use the same existing local route. Optional separate vision and coding models can be selected only from models already installed in VoidAgent's Ollama store; no model is downloaded or silently substituted.
- Cyber Protection offers read-only file hash, file-header/type, Authenticode signature and static warning checks; QR text/link decoding without opening; and URL warning checks. None gives a blanket safe verdict. A Windows filesystem-event watcher for Downloads is disabled until enabled. It waits for a stable, non-partial file, then adds UI and native tray warnings for suspicious findings. It does not execute, upload, delete or quarantine files.
- The separate Microsoft Defender custom scan requires tool approval. It uses `MpCmdRun.exe -Scan -ScanType 3 -File ... -DisableRemediation`. Defender cloud/sample settings are checked first; if enabled, the scan requires a separate cloud-consent choice. It never runs automatically on download. Microsoft's [MpCmdRun reference](https://learn.microsoft.com/en-us/defender-endpoint/command-line-arguments-microsoft-defender-antivirus) documents custom scans, `-File`, and `-DisableRemediation`.
- Coding Studio gains read-only Git workspace status, a saved unified diff and approved single-file rollback with an unchanged-file hash guard. Overwrites preserve a local revision. Python/C/C++ execution remains approval gated and bounded; a missing `hashlib` import in the build adapter was fixed.
- Native WebEngine's background color now matches Liquid Void during load, and the page backdrop no longer fades on view changes. A diagnostic native frame sampler checks for near-white frames during navigation.

## Evidence from this machine

- Full suite: 26 passed, 1 skipped. New tests cover direct voice-command routing even with the model offline, a disguised executable, local QR decoding without opening, a suspicious completed-download event, revision diff/rollback and Python execution.
- Real browser: video result “Learn Python - Full Course for Beginners [Tutorial]” opened at `https://www.youtube.com/watch?v=rfscVS0vtbw`, with HTTP 200 and playback time advancing. Live `https://example.com/` navigation and visible text reading returned its exact URL and title.
- Screen/window API: five visible windows enumerated; primary-screen capture returned one unsaved frame. The installed model reports `completion`, `vision`, `tools` and `thinking`; it read a local synthetic image as `VOID42` where the image showed `VOID 42`.
- Windows native diagnostic: 48 frames across Home, Cyber Protection and Browser; maximum near-white fraction 0.021, with no frame above the 0.7 flash threshold. Native screenshots and `builds/voice-native-flash-check.json` hold the evidence. This is a bounded visual sample, not a long-run guarantee.
- UI smoke check: Music Center absent, Cyber Protection/first-video/Defender controls present, six screen/window choices, all three microphone modes, and no JavaScript page errors.
- A real microphone invocation recognized ambient speech with confidence 0.059; a simultaneous TTS/listening probe completed TTS and returned unrelated low-confidence speech. Neither is an accepted spoken command. The simulated text intent tests are separate from these hardware observations.
- Real Defender benign-file probe returned `0x80004005` and code 2 with the test file unchanged. Its scan result is **failed/unverified** on this account; the app reports the command output rather than claiming a clean scan.

## Limits

This is repeated Windows dictation, not a dedicated low-power wake-word engine or continuous audio model. Real spoken command recognition, spoken approval, and spoken TTS barge-in need a supervised hardware test. A selected window is captured from its screen rectangle; another window covering it can appear in the image. The model's advertised vision/tool capabilities do not establish strong general coding quality; the synthetic OCR test dropped a space. Browser playback can vary by page, login, ads and autoplay. Downloads alerts use warning signs rather than malware certainty, and the watcher examines the standard user Downloads folder. The Defender scan can require elevation and may be unavailable on some systems; real-time Defender behavior outside VoidAgent is governed by Windows settings. Approved code/terminal processes run with the user's OS privileges; the workspace path check is not an OS sandbox.

## Preservation

`D:\VoidAgent\builds\pre-voice-protection-2026-11-27` contains the prior source/UI, a consistent SQLite backup and preferences copy. Existing live data and workspace contents were retained. `D:\Eventy` was not accessed or modified.
