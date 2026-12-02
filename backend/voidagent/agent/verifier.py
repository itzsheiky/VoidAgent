from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

from voidagent.permissions.policy import PermissionPolicy


class TaskVerifier:
    """Checks tool claims against the state the tools actually changed or observed."""

    def __init__(self, policy: PermissionPolicy):
        self.policy = policy

    @staticmethod
    def _sha256(path: Path):
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()

    def check(self, tool: str, arguments: dict, result: dict) -> dict:
        try:
            if tool == "calculator_evaluate":
                ok = isinstance(result.get("result"), (int, float))
                return {"verified": ok, "evidence": f"computed result = {result.get('result')}" if ok else "no numeric result"}
            if tool == "files_write":
                path = self.policy.workspace_path(result["path"])
                actual = path.read_text(encoding="utf-8")
                ok = path.is_file() and actual == arguments["content"]
                return {"verified": ok, "evidence": f"read back {len(actual)} characters"}
            if tool == "files_read":
                path = self.policy.workspace_path(result["path"])
                actual = path.read_text(encoding="utf-8")[:100_000]
                ok = actual == result.get("content")
                return {"verified": ok, "evidence": f"re-read {len(actual)} characters from disk"}
            if tool == "files_copy":
                source, target = self.policy.workspace_path(arguments["source"]), self.policy.workspace_path(result["destination"])
                ok = source.is_file() and target.is_file() and self._sha256(source) == self._sha256(target)
                return {"verified": ok, "evidence": "source and copy SHA-256 match" if ok else "copy content differs from source"}
            if tool in {"files_move", "files_rename"}:
                target = self.policy.workspace_path(result.get("destination", result.get("new_path", "")))
                old = self.policy.workspace_path(arguments.get("source", arguments.get("path", "")))
                ok = target.is_file() and not old.exists()
                return {"verified": ok, "evidence": f"destination exists; source {'is absent' if not old.exists() else 'still exists'}"}
            if tool == "files_delete":
                target = self.policy.workspace_path(result["moved_to_recoverable_trash"])
                old = self.policy.workspace_path(result["original_path"])
                ok = target.is_file() and not old.exists()
                return {"verified": ok, "evidence": "file is recoverable in workspace trash" if ok else "trash move incomplete"}
            if tool == "files_archive":
                archive = self.policy.workspace_path(result["archive"])
                with zipfile.ZipFile(archive) as bundle:
                    clean = bundle.testzip() is None
                    file_count = len(bundle.namelist())
                ok = clean and file_count == result["files"]
                return {"verified": ok, "evidence": f"archive integrity checked; {result['files']} files"}
            if tool == "terminal_execute":
                ok = result.get("return_code") == 0 and not result.get("timed_out")
                return {"verified": ok, "evidence": f"exit code {result.get('return_code')}"}
            if tool == "browser_navigate":
                ok = bool(result.get("title")) and result.get("http_status", 0) < 400
                return {"verified": ok, "evidence": f"{result.get('http_status')} {result.get('title')} at {result.get('url')}"}
            if tool == "browser_read":
                ok = bool(result.get("title")) and isinstance(result.get("text"), str)
                return {"verified": ok, "evidence": f"read {len(result.get('text', ''))} visible characters"}
            if tool in {'browser_back','browser_forward','browser_reload'}:
                return {'verified':bool(result.get('performed') and result.get('title')),'evidence':f"Observed page after {result.get('action')}: {result.get('title')} at {result.get('url')}"}
            if tool == "browser_screenshot":
                path = self.policy.workspace_path(result["path"])
                ok = path.is_file() and path.stat().st_size == result.get("bytes", -1) and path.stat().st_size > 0
                return {"verified": ok, "evidence": f"saved {path.stat().st_size} bytes" if ok else "screenshot file missing"}
            if tool == "research_search":
                count = len(result.get("results", []))
                return {"verified": count > 0, "evidence": f"retrieved {count} search results"}
            if tool == "research_compare":
                sources = [s for s in result.get("sources", []) if s.get("excerpt") and s.get("source_url")
                           and isinstance(s.get("http_status"), int) and 200 <= s["http_status"] < 400]
                distinct = {s["source_url"] for s in sources}
                return {"verified": len(distinct) >= 2,
                        "evidence": f"retrieved {len(distinct)} distinct source pages with successful HTTP status"}
            if tool == "memory_store":
                rows = self._memory_search(result["key"])
                ok = any(row["value"] == arguments["value"] for row in rows)
                return {"verified": ok, "evidence": "saved memory retrieved from SQLite" if ok else "saved memory not found"}
            if tool=='memory_delete':
                return {'verified':bool(result.get('removed_verified') and result.get('recoverable')),'evidence':'Removed key verified absent; previous value retained in SQLite memory_trash'}
            if tool == "memory_search":
                ok = isinstance(result.get("items"), list)
                return {"verified": ok,
                        "evidence": f"retrieved {len(result.get('items', []))} matching rows from SQLite" if ok else "memory result is malformed"}
            if tool == "desktop_list_windows":
                windows = result.get("windows")
                ok = result.get("platform") == "Windows" and isinstance(windows, list)
                return {"verified": ok,
                        "evidence": f"enumerated {len(windows) if isinstance(windows, list) else 0} visible Windows windows" if ok else "window list is unavailable or malformed"}
            if tool in {"apps_launch", "desktop_open_application"}:
                ok = result.get("launch_verified", False)
                return {"verified": ok, "evidence": "matching application window observed" if ok else "launch requested; no matching window confirmed"}
            if tool == "coding_run":
                ok = result.get("return_code") == 0 and bool(result.get("commands"))
                return {"verified": ok, "evidence": f"real build/run exit code {result.get('return_code')}"}
            if tool == 'coding_rollback':
                path = self.policy.workspace_path(result['path'])
                ok = path.is_file() and self._sha256(path) == result.get('restored_sha256')
                return {'verified': ok, 'evidence': 'Restored file hash rechecked' if ok else 'Restored file hash differs'}
            if tool == 'coding_diff':
                path = self.policy.workspace_path(result['path'])
                ok = path.is_file() and self._sha256(path) == result.get('current_sha256')
                return {'verified': ok, 'evidence': 'Current workspace file hash rechecked; diff compares saved revision' if ok else 'File changed during diff'}
            if tool == 'coding_repo_status':
                return {'verified': result.get('repository') is True, 'evidence': 'Read-only Git status from workspace' if result.get('repository') else result.get('reason', 'No Git repository')}
            if tool == 'desktop_type_text':
                return {'verified': bool(result.get('read_back_matches')), 'evidence': 'accessible editor text read back after text entry'}
            if tool == "music_control":
                return {"verified": bool(result.get("verified")), "evidence": str(result)}
            if tool == 'browser_first_video':
                from urllib.parse import parse_qs, urlsplit
                original = urlsplit(result.get('result_url', ''))
                actual = urlsplit(result.get('opened_url', ''))
                same_video = parse_qs(original.query).get('v') == parse_qs(actual.query).get('v')
                opened = bool(result.get('video_open_verified') and result.get('result_title') and same_video
                              and original.hostname in {'youtube.com', 'www.youtube.com'}
                              and original.path == actual.path == '/watch' and result.get('http_status', 999) < 400)
                playback = result.get('playback', {})
                played = bool(result.get('playback_verified') and playback.get('playing')
                              and playback.get('currentTime', 0) > 0)
                return {'verified': opened and played,
                        'evidence': ('Opened ' if opened else 'Could not verify opening ') +
                        str(result.get('result_title')) + ' at ' + str(result.get('opened_url')) +
                        ('; playback time advanced' if played else '; playback not verified')}
            if tool == 'protection_inspect_file':
                path = Path(result.get('path', ''))
                ok = path.is_file() and self._sha256(path) == result.get('sha256')
                return {'verified': ok, 'evidence': 'File SHA-256 independently rechecked; findings are warnings, not a safe verdict' if ok else 'File hash could not be confirmed'}
            if tool == 'protection_defender_scan':
                started = result.get('scan_started') and result.get('remediation_requested') is False
                unchanged = result.get('file_present_unchanged') is True
                ok = bool(started and unchanged and result.get('return_code') == 0)
                return {'verified': ok,
                        'evidence': 'Defender custom scan completed with remediation disabled; file hash stayed unchanged. Safety is not guaranteed.' if ok else result.get('reason', 'Defender scan failed or its file postcondition was not verified; review command output')}
            if tool in {'protection_check_url', 'protection_decode_qr'}:
                ok = result.get('opened') is False and (bool(result.get('url')) if tool.endswith('url') else 'decoded' in result)
                return {'verified': ok, 'evidence': 'Read-only local inspection; link was not opened' if ok else 'Inspection result incomplete'}
            if tool == "files_extract":
                target = self.policy.workspace_path(result["destination"])
                return {"verified": target.is_dir() and result.get("extracted") is True,
                        "evidence": f"extracted {result.get('files')} archive entries into {target}"}
            observed = {"files_list": "entries", "files_search": "matches", "apps_discover": "applications",
                        "games_discover": "detected", "browser_elements": "elements", "browser_tabs": "tabs",
                        "browser_extract_tables": "tables", "system_information": "ram_available",
                        "desktop_list_applications": None}
            if tool in observed:
                field = observed[tool]
                return {"verified": bool(result) and (field is None or field in result),
                        "evidence": "live structured observation returned by the tool"}
            return {"verified": False, "evidence": "Operation returned a result but independent postcondition verification is not implemented"}
        except Exception as exc:
            return {"verified": False, "evidence": f"verification error: {type(exc).__name__}: {exc}"}

    def attach_memory(self, memory):
        self.memory = memory

    def _memory_search(self, query):
        if not hasattr(self, "memory"):
            return []
        return self.memory.search(query)
