from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


DEFAULT_MODEL = "fredrezones55/Qwen3.5-Uncensored-HauhauCS-Aggressive:4b"


@dataclass(frozen=True)
class Settings:
    home: Path
    workspace: Path
    database: Path
    ollama_url: str
    model: str
    context_tokens: int = 4096
    gpu_layers: int = 99
    output_tokens: int = 1024
    temperature: float = 0.2
    max_steps: int = 12
    request_timeout: float = 120.0

    @classmethod
    def load(cls) -> "Settings":
        home = Path(os.getenv("VOIDAGENT_HOME", Path(__file__).resolve().parents[2])).expanduser().resolve()
        workspace = Path(os.getenv("VOIDAGENT_WORKSPACE", home / "workspace")).expanduser().resolve()
        data = home / "data"
        workspace.mkdir(parents=True, exist_ok=True)
        data.mkdir(parents=True, exist_ok=True)
        return cls(
            home=home,
            workspace=workspace,
            database=Path(os.getenv("VOIDAGENT_DB", data / "voidagent.sqlite3")).expanduser().resolve(),
            ollama_url=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11436").rstrip("/"),
            model=os.getenv("VOIDAGENT_MODEL", DEFAULT_MODEL),
            context_tokens=max(1024, int(os.getenv("VOIDAGENT_CONTEXT_TOKENS", "4096"))),
            gpu_layers=max(0, int(os.getenv("VOIDAGENT_GPU_LAYERS", "99"))),
            output_tokens=max(128, min(8192, int(os.getenv("VOIDAGENT_OUTPUT_TOKENS", "1024")))),
            temperature=max(0.0, min(2.0, float(os.getenv("VOIDAGENT_TEMPERATURE", "0.2")))),
            max_steps=max(1, min(32, int(os.getenv("VOIDAGENT_MAX_STEPS", "12")))),
        )
