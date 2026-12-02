from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from voidagent.config import Settings


class ManagedOllamaService:
    """Starts a project-isolated Ollama instance with its model store under VoidAgent home."""

    def __init__(self, settings: Settings):
        self.settings = settings
        parsed = urlsplit(settings.ollama_url)
        self.is_managed_endpoint = parsed.hostname in {"127.0.0.1", "localhost", "::1"} and parsed.port == 11436
        self.model_store = settings.home / "models"
        self.state_file = settings.home / "data" / "ollama-service.json"
        self.log_file = settings.home / "logs" / "ollama-service.log"

    def _online(self):
        try:
            response = httpx.get(f"{self.settings.ollama_url}/api/tags", timeout=1.5)
            return response.status_code == 200
        except httpx.HTTPError:
            return False

    @staticmethod
    def _child_environment():
        allowed = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATHEXT", "COMSPEC",
                   "USERPROFILE", "LOCALAPPDATA", "APPDATA", "PROGRAMDATA", "NVIDIA_VISIBLE_DEVICES")
        env = {name: os.environ[name] for name in allowed if name in os.environ}
        return env

    def ensure_running(self):
        if self._online():
            return {"started": False, "online": True, "endpoint": self.settings.ollama_url,
                    "model_store": str(self.model_store)}
        if not self.is_managed_endpoint:
            raise RuntimeError(f"Configured Ollama endpoint is offline: {self.settings.ollama_url}")
        executable = shutil.which("ollama")
        if not executable:
            raise RuntimeError("Ollama executable is not installed or not on PATH")
        self.model_store.mkdir(parents=True, exist_ok=True)
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
        if self.log_file.exists() and self.log_file.stat().st_size > 10_000_000:
            self.log_file.replace(self.log_file.with_suffix(".previous.log"))
        env = self._child_environment()
        env.update({"OLLAMA_HOST": "127.0.0.1:11436", "OLLAMA_MODELS": str(self.model_store),
                    "OLLAMA_NUM_PARALLEL": "1", "OLLAMA_MAX_LOADED_MODELS": "1",
                    "OLLAMA_KEEP_ALIVE": "5m", "OLLAMA_MAX_QUEUE": "16"})
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        with self.log_file.open("ab") as log:
            process = subprocess.Popen([executable, "serve"], cwd=self.settings.home, env=env,
                                       stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                       creationflags=flags, start_new_session=os.name != "nt")
        last_error = ""
        for _ in range(60):
            if process.poll() is not None:
                raise RuntimeError(f"Dedicated Ollama exited with code {process.returncode}; see {self.log_file}")
            if self._online():
                state = {"pid": process.pid, "endpoint": self.settings.ollama_url,
                         "model_store": str(self.model_store), "executable": executable,
                         "started_at": time.time()}
                self.state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")
                return {"started": True, "online": True, "endpoint": self.settings.ollama_url,
                        "model_store": str(self.model_store), "pid": process.pid}
            time.sleep(0.5)
        raise RuntimeError(f"Dedicated Ollama did not start at {self.settings.ollama_url}; see {self.log_file}. {last_error}")
