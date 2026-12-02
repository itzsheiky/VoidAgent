"""Cached Windows application and game discovery; never reads credentials."""
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import psutil


class WindowsApps:
    def __init__(self, home):
        self.home = home
        self.cache = home / "data" / "applications.json"

    def discover(self, refresh=False):
        if not refresh and self.cache.exists() and time.time()-self.cache.stat().st_mtime < 3600:
            return json.loads(self.cache.read_text(encoding="utf-8"))
        script = 'Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress'
        result = subprocess.run(["powershell.exe", "-NoProfile", "-Command", script],
                                capture_output=True, timeout=25, creationflags=0x08000000)
        raw = result.stdout.decode("utf-8-sig", errors="replace")
        rows = json.loads(raw or "[]")
        if isinstance(rows, dict):
            rows = [rows]
        apps = [{"name": row["Name"], "app_id": row["AppID"], "source": "Windows Start Apps"}
                for row in rows if "eventy" not in row["Name"].casefold()]
        known = {"Calculator": "calc.exe", "Notepad": "notepad.exe", "File Explorer": "explorer.exe",
                 "Task Manager": "taskmgr.exe", "Visual Studio Code": "code.cmd"}
        for name, executable in known.items():
            path = shutil.which(executable)
            if path:
                apps.append({"name": name, "executable": path, "source": "PATH"})
        # Registered App Paths supplements Start Apps without scanning entire disks.
        import winreg
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(root, r'Software\Microsoft\Windows\CurrentVersion\App Paths') as key:
                    for index in range(winreg.QueryInfoKey(key)[0]):
                        try:
                            child = winreg.EnumKey(key, index)
                            with winreg.OpenKey(key, child) as entry:
                                path = str(winreg.QueryValue(entry, None)).strip('"')
                            if Path(path).is_file() and "eventy" not in path.casefold():
                                apps.append({"name": Path(child).stem, "executable": path,
                                             "source": "Windows App Paths registry"})
                        except OSError:
                            continue
            except OSError:
                pass
        self.cache.parent.mkdir(parents=True, exist_ok=True)
        self.cache.write_text(json.dumps(apps, ensure_ascii=False), encoding="utf-8")
        return apps

    def launch(self, name):
        if any(term in name.casefold() for term in ('uninstall', 'eventy', 'powershell', 'command prompt', 'registry editor', 'format')):
            raise PermissionError('This application requires a separately approved terminal action or is protected')
        aliases = {"calculator": "Calculator", "explorer": "File Explorer", "edge": "Microsoft Edge",
                   "chrome": "Google Chrome", "vscode": "Visual Studio Code", "notepad": "Notepad"}
        name = aliases.get(name.casefold(), name)
        rows = self.discover()
        matches = [row for row in rows if row["name"].casefold() == name.casefold()]
        if not matches:
            matches = [row for row in rows if name.casefold() in row["name"].casefold()]
        if not matches:
            raise FileNotFoundError(f"No installed application matches {name!r}")
        matches = [row for row in matches if not any(term in row['name'].casefold() for term in ('uninstall', 'remove ', 'eventy'))]
        if not matches:
            raise PermissionError('Uninstallers and protected project applications cannot be launched')
        row = next((x for x in matches if x.get("executable")), matches[0])
        before = set(psutil.pids())
        if row.get("executable") and not row["executable"].endswith(".cmd"):
            subprocess.Popen([row["executable"]], creationflags=0x08000000)
        else:
            subprocess.Popen(["explorer.exe", "shell:AppsFolder\\"+row.get("app_id", "Microsoft.VisualStudioCode")])
        from pywinauto import Desktop
        keywords = [name.casefold()]
        evidence = []
        for _ in range(12):
            time.sleep(0.3)
            for window in Desktop(backend="uia").windows(visible_only=True):
                try:
                    title = window.window_text()
                    if any(word in title.casefold() for word in keywords):
                        evidence.append({"title": title, "pid": window.process_id()})
                except Exception:
                    pass
            if evidence:
                break
        return {"application": row["name"], "source": row["source"], "windows": evidence,
                "new_process_ids": sorted(set(psutil.pids())-before), "launch_verified": bool(evidence)}

    def games(self):
        rows = [row for row in self.discover() if 'uninstall' not in row['name'].casefold() and any(term in row["name"].casefold() for term in
                ("steam", "epic", "genshin", "zenless", "wuthering", "hoyoplay", "neverness", "silver palace"))]
        manifests = Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "Epic/EpicGamesLauncher/Data/Manifests"
        if manifests.is_dir():
            for manifest in list(manifests.glob("*.item"))[:200]:
                try:
                    value = json.loads(manifest.read_text(encoding="utf-8"))
                    rows.append({"name": value["DisplayName"], "install_path": value.get("InstallLocation"),
                                 "source": "Epic installation manifest"})
                except (ValueError, KeyError, OSError):
                    continue
        processes = []
        for proc in psutil.process_iter(["pid", "name", "create_time"]):
            if any(term in (proc.info["name"] or "").casefold() for term in
                   ("genshin", "zenless", "wuthering", "steam", "epicgames", "hoyoplay")):
                processes.append({**proc.info, "session_seconds": round(time.time()-proc.info["create_time"])})
        return {"detected": rows, "running": processes, "scanned": "Start Apps and Epic manifests; no disk-wide scan"}
