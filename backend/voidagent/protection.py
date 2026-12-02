"""Local, read-only cyber protection, threat intelligence, and download monitoring."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from voidagent.security.analyzer import (
    calculate_entropy,
    calculate_hashes,
    check_authenticode,
    identify_magic_type,
    inspect_file_deep,
)
from voidagent.security.dev_toolkit import scan_project_security
from voidagent.security.network_monitor import get_network_security_overview
from voidagent.security.qr_scanner import decode_qr_comprehensive
from voidagent.security.quarantine import (
    delete_quarantined_file,
    export_security_report,
    list_incidents,
    list_quarantined_files,
    log_incident,
    quarantine_file,
    restore_file,
)
from voidagent.security.scam_analyzer import analyze_scam_content
from voidagent.security.system_health import get_system_security_report
from voidagent.security.threat_intel import (
    get_public_config_status,
    load_security_config,
    query_abuseipdb,
    query_osv_package,
    query_virustotal_hash,
    save_security_config,
)
from voidagent.security.url_scanner import inspect_url_comprehensive

PARTIAL = {'.crdownload', '.part', '.partial', '.tmp'}
EXECUTABLE = {'.exe', '.dll', '.msi', '.scr', '.ps1', '.bat', '.cmd', '.js', '.vbs', '.lnk'}


def resolve_clean_path(path: str, base: Path | None = None) -> Path:
    """Clean quoted strings, normalize separators, handle spaces, parentheses and Unicode."""
    clean = str(path).strip()
    if len(clean) >= 2 and clean[0] == clean[-1] and clean[0] in {'"', "'"}:
        clean = clean[1:-1]
    if not clean:
        raise ValueError('File path is empty')
    clean = os.path.expandvars(os.path.expanduser(clean))
    candidate = Path(clean)
    if not candidate.is_absolute() and base is not None:
        candidate = base / candidate
    if candidate.is_symlink():
        raise ValueError('Symbolic links are not accepted for file inspection')
    return candidate.resolve(strict=True)


def permitted_path(path: str, workspace: Path | None = None, downloads: Path | None = None, allow_system: bool = False) -> Path:
    """Validate and resolve target file path, properly handling quotes, spaces, parentheses, and drives."""
    candidate = resolve_clean_path(path, workspace)
    if not candidate.is_file():
        raise ValueError('Select a regular file')

    # If bounded to workspace / downloads
    if not allow_system and workspace is not None and downloads is not None:
        if not any(candidate.is_relative_to(root.resolve()) for root in (workspace, downloads)):
            raise ValueError('File must be in the VoidAgent workspace or Downloads')

    if candidate.stat().st_size > 200_000_000:
        raise ValueError('Inspection limit is 200 MB')

    return candidate


def true_type(head: bytes) -> str:
    """Backward compatible signature type identification."""
    return identify_magic_type(head)


def _signature(path: Path) -> dict:
    """Backward compatible Authenticode query."""
    return check_authenticode(path)


def inspect_file(path: Path) -> dict:
    """Perform layered static analysis on a file without executing it."""
    return inspect_file_deep(path)


def inspect_url(value: str) -> dict:
    """Inspect URL for phishing, homographs, redirects, and SSL without opening."""
    return inspect_url_comprehensive(value)


def decode_qr(path: Path) -> dict:
    """Decode single or multiple QR codes and inspect URLs/UPI without opening."""
    return decode_qr_comprehensive(path)


def defender_scan(path: Path, allow_cloud: bool = False) -> dict:
    """Explicit custom scan with Defender remediation disabled; cloud use needs consent."""
    if os.name != 'nt':
        raise RuntimeError('Microsoft Defender scan is available on Windows only')

    script = "$p=Get-MpPreference; @{maps=[int]$p.MAPSReporting; samples=[int]$p.SubmitSamplesConsent} | ConvertTo-Json -Compress"
    preference = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script],
                                capture_output=True, text=True, timeout=8,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if preference.returncode:
        raise RuntimeError('Cannot read Defender cloud/sample settings; scan was not started')
    try:
        cloud = json.loads(preference.stdout)
    except ValueError as exc:
        raise RuntimeError('Defender settings response was invalid; scan was not started') from exc

    if not allow_cloud and (cloud.get('maps') != 0 or cloud.get('samples') != 0):
        return {
            'status': 'blocked_cloud',
            'reason': 'Defender cloud or sample submission is configured; separate consent is required',
            'cloud_settings': cloud,
            'scan_started': False,
            'uploaded_by_voidagent': False
        }

    program_data = Path(os.environ.get('ProgramData', r'C:\ProgramData'))
    platform_root = program_data / 'Microsoft' / 'Windows Defender' / 'Platform'
    candidates = sorted(platform_root.glob('*/MpCmdRun.exe'), reverse=True)
    candidates.append(Path(os.environ.get('ProgramFiles', r'C:\Program Files')) / 'Windows Defender' / 'MpCmdRun.exe')
    executable = next((item for item in candidates if item.is_file()), None)
    if executable is None:
        raise RuntimeError('MpCmdRun.exe was not found; scan was not started')

    before = path.stat().st_size
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    command = [str(executable), '-Scan', '-ScanType', '3', '-File', str(path), '-DisableRemediation']

    try:
        result = subprocess.run(command, capture_output=True, text=True, errors='replace', timeout=90,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.TimeoutExpired:
        return {
            'status': 'timeout',
            'scan_started': True,
            'file_present': path.is_file(),
            'uploaded_by_voidagent': False,
            'remediation_requested': False
        }

    present = path.is_file() and path.stat().st_size == before and hashlib.sha256(path.read_bytes()).hexdigest() == digest
    return {
        'status': 'completed' if result.returncode == 0 else 'review_output',
        'scan_started': True,
        'return_code': result.returncode,
        'output': (result.stdout + '\n' + result.stderr)[-6000:],
        'file_present_unchanged': present,
        'sha256_before': digest,
        'remediation_requested': False,
        'uploaded_by_voidagent': False,
        'assessment': 'Defender output requires review; no blanket safe verdict'
    }


class DownloadMonitor:
    """Lightweight defensive folder monitoring service. Alerts only after downloads complete."""

    def __init__(self, downloads: Path, workspace: Path):
        self.downloads = downloads
        self.workspace = workspace
        self._stop = threading.Event()
        self._thread = None
        self._handle = None
        self._ready = threading.Event()
        self._error = None
        self._seen = {}
        self._alerts = []
        self._lock = threading.Lock()

    def start(self):
        if os.name != 'nt':
            raise RuntimeError('Downloads event monitoring is available on Windows only')
        if self._thread and self._thread.is_alive():
            if not self._stop.is_set():
                return self.status()
            self._thread.join(timeout=2)
            if self._thread.is_alive():
                raise RuntimeError('Previous Downloads watcher is still stopping')
        self.downloads.mkdir(parents=True, exist_ok=True)
        self._stop.clear()
        self._ready.clear()
        self._error = None
        self._seen = {p.name: (p.stat().st_size, p.stat().st_mtime_ns)
                      for p in self.downloads.iterdir() if p.is_file()}
        self._thread = threading.Thread(target=self._watch, daemon=True, name='voidagent-download-watch')
        self._thread.start()
        if not self._ready.wait(2) or self._error:
            raise RuntimeError(self._error or 'Downloads watcher did not start')
        return self.status()

    def stop(self):
        self._stop.set()
        if self._handle is not None:
            try:
                import win32file
                win32file.CancelIoEx(self._handle, None)
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2)
        return self.status()

    def status(self):
        with self._lock:
            return {
                'enabled': bool(self._thread and self._thread.is_alive() and not self._stop.is_set()),
                'folder': str(self.downloads),
                'alerts': list(self._alerts[-30:]),
                'error': self._error
            }

    def _watch(self):
        import win32con
        import win32file
        try:
            handle = win32file.CreateFile(
                str(self.downloads),
                0x0001,  # FILE_LIST_DIRECTORY
                win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE | win32con.FILE_SHARE_DELETE,
                None,
                win32con.OPEN_EXISTING,
                win32con.FILE_FLAG_BACKUP_SEMANTICS,
                None
            )
        except Exception as exc:
            self._error = str(exc)
            self._ready.set()
            return

        self._handle = handle
        self._ready.set()
        try:
            while not self._stop.is_set():
                try:
                    changes = win32file.ReadDirectoryChangesW(
                        handle, 8192, False,
                        win32con.FILE_NOTIFY_CHANGE_FILE_NAME | win32con.FILE_NOTIFY_CHANGE_SIZE | win32con.FILE_NOTIFY_CHANGE_LAST_WRITE,
                        None, None
                    )
                except Exception:
                    if self._stop.is_set():
                        break
                    raise

                for _, name in changes:
                    path = self.downloads / name
                    if path.suffix.lower() in PARTIAL:
                        continue

                    # Wait for file write stabilization
                    for _ in range(5):
                        if self._stop.wait(1):
                            break
                        try:
                            first = path.stat()
                            if not path.is_file() or first.st_size == 0:
                                continue
                            if self._stop.wait(1):
                                break
                            second = path.stat()
                            if first.st_size != second.st_size or first.st_mtime_ns != second.st_mtime_ns:
                                continue
                            stamp = (second.st_size, second.st_mtime_ns)
                            if self._seen.get(name) == stamp:
                                break

                            checked_path = permitted_path(str(path), self.workspace, self.downloads)
                            report = inspect_file(checked_path)
                            self._seen[name] = stamp
                            if report.get('findings'):
                                alert = {
                                    'name': name,
                                    'time': time.time(),
                                    'findings': report['findings'],
                                    'sha256': report['sha256'],
                                    'assessment': report.get('assessment', 'Suspicious indicators')
                                }
                                with self._lock:
                                    self._alerts.append(alert)
                                log_incident('Suspicious Download', str(path), 'Suspicious',
                                             report['findings'][0], {'sha256': report['sha256']}, 'Alerted')
                            break
                        except (OSError, ValueError):
                            continue
        except Exception as exc:
            self._error = str(exc)
        finally:
            self._handle = None
            try:
                win32file.CloseHandle(handle)
            except Exception:
                pass
