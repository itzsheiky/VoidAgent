from __future__ import annotations

import os
import platform
import shutil
import subprocess
import time
from pathlib import Path


class DesktopRuntime:
    """Limited local desktop adapter; Wayland restrictions are detected explicitly."""

    ALLOWED_APPS = {"calculator": "calc.exe", "notepad": "notepad.exe", "explorer": "explorer.exe"}

    def __init__(self, workspace: Path):
        self.workspace = workspace.resolve()

    def _windows(self):
        if platform.system() != "Windows":
            raise RuntimeError("Windows UI Automation is available only on Windows")
        try:
            from pywinauto import Desktop
        except ImportError as exc:
            raise RuntimeError("Install desktop extras with: pip install -e '.[desktop]'") from exc
        return Desktop(backend="uia")

    def list_applications(self):
        if platform.system() == "Windows":
            return {name: {"available": bool(shutil.which(exe)), "command": exe}
                    for name, exe in self.ALLOWED_APPS.items()}
        if os.getenv("XDG_SESSION_TYPE", "").casefold() == "wayland":
            return {"platform": platform.system(), "session": "wayland", "desktop_control": False,
                    "reason": "The current Wayland session does not expose the automation interfaces VoidAgent requires."}
        candidates = {"calculator": ("gnome-calculator", "kcalc", "galculator"),
                      "notepad": ("gedit", "mousepad", "xed"), "explorer": ("xdg-open",)}
        return {name: {"available": next((shutil.which(cmd) for cmd in choices if shutil.which(cmd)), None) is not None}
                for name, choices in candidates.items()}

    def list_windows(self):
        if platform.system() == "Windows":
            rows = []
            for window in self._windows().windows(visible_only=True):
                try:
                    title = window.window_text().strip()
                    if title:
                        rows.append({"title": title, "handle": window.handle,
                                     "process_id": window.process_id(), "class_name": window.class_name()})
                except Exception:
                    continue
            return {"platform": "Windows", "windows": rows[:200]}
        session = os.getenv("XDG_SESSION_TYPE", "").casefold()
        if session == "wayland":
            raise RuntimeError("Window enumeration is unavailable in this Wayland compositor")
        wmctrl = shutil.which("wmctrl")
        if not wmctrl:
            raise RuntimeError("Install wmctrl for X11 window enumeration")
        result = subprocess.run([wmctrl, "-l"], capture_output=True, text=True, timeout=5, check=False)
        return {"platform": platform.system(), "windows": result.stdout[:20_000]}

    def open_application(self, name: str):
        key = name.casefold().strip()
        if platform.system() == "Windows":
            from voidagent.tools.windows_apps import WindowsApps
            return WindowsApps(self.workspace.parent).launch(name)
        if os.getenv("XDG_SESSION_TYPE", "").casefold() == "wayland":
            raise RuntimeError("Application launch is available, but desktop observation/control is limited on Wayland")
        choices = {"calculator": ("gnome-calculator", "kcalc", "galculator"),
                   "notepad": ("gedit", "mousepad", "xed"), "explorer": ("xdg-open",)}
        if key not in choices:
            raise ValueError("Allowed applications: calculator, notepad, explorer")
        command = next((shutil.which(item) for item in choices[key] if shutil.which(item)), None)
        if not command:
            raise FileNotFoundError(f"No supported {key} application was found")
        target = str(self.workspace) if key == "explorer" else command
        process = subprocess.Popen([command, target] if key == "explorer" else [command],
                                   cwd=self.workspace, start_new_session=True)
        return {"application": key, "pid": process.pid, "platform": platform.system()}

    def switch_window(self, title: str):
        if platform.system() != "Windows":
            raise RuntimeError("Accessible window switching is not implemented for this Linux session")
        from pywinauto import Application
        app = Application(backend="uia").connect(title=title, timeout=3)
        window = app.top_window()
        window.set_focus()
        return {"focused_title": window.window_text(), "handle": window.handle}

    def window_action(self, title, action):
        from pywinauto import Application
        window = Application(backend="uia").connect(title=title, timeout=3).top_window()
        if action == "focus":
            window.set_focus()
        else:
            getattr(window, action)()
        return {"title": window.window_text(), "requested_action": action,
                "observed_state": window.get_show_state()}

    def close_window(self, title: str):
        if platform.system() != "Windows":
            raise RuntimeError("Graceful window closing is not implemented for this Linux session")
        from pywinauto import Application
        app = Application(backend="uia").connect(title=title, timeout=3)
        window = app.top_window()
        actual = window.window_text()
        window.close()  # sends a graceful close request; does not force-kill the process
        return {"close_requested_for": actual, "pid": window.process_id()}

    def type_text(self, title: str, text: str):
        if platform.system() != "Windows":
            raise RuntimeError("Accessible text entry is not implemented for this Linux session")
        from pywinauto import Application
        app = Application(backend="uia").connect(title=title, timeout=3)
        window = app.top_window()
        window.set_focus()
        editors = window.descendants(control_type='Edit') or window.descendants(control_type='Document')
        if not editors:
            raise RuntimeError('No accessible text editor found; refusing blind typing')
        editor = editors[0]
        editor.set_focus()
        try:
            editor.set_edit_text(text)
        except Exception:
            editor.type_keys(text, with_spaces=True, vk_packet=True)
        actual = editor.window_text()
        try:
            actual = editor.iface_value.CurrentValue
        except Exception:
            pass
        return {"window": window.window_text(), "characters_typed": len(text),
                "read_back_matches": text in actual}

    def screenshot(self, path: str):
        import pyautogui
        target = (self.workspace / path).resolve(strict=False)
        try:
            target.relative_to(self.workspace)
        except ValueError as exc:
            raise PermissionError("Screenshot path is outside the authorized workspace") from exc
        target.parent.mkdir(parents=True, exist_ok=True)
        image = pyautogui.screenshot()
        image.save(target)
        return {"path": str(target), "width": image.width, "height": image.height,
                "bytes": target.stat().st_size}
