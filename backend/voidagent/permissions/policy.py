from __future__ import annotations

from pathlib import Path


class PermissionDenied(Exception):
    pass


class PermissionPolicy:
    """Enforces workspace-only file access independently of model output."""

    def __init__(self, workspace: Path):
        self.workspace = workspace.resolve()

    def workspace_path(self, raw: str) -> Path:
        candidate = Path(raw).expanduser()
        if not candidate.is_absolute():
            candidate = self.workspace / candidate
        resolved = candidate.resolve(strict=False)
        try:
            resolved.relative_to(self.workspace)
        except ValueError as exc:
            raise PermissionDenied(f"Path is outside the authorized workspace: {resolved}") from exc
        # Resolve existing parents to catch junction/symlink escapes before writes.
        probe = resolved
        while not probe.exists() and probe != probe.parent:
            probe = probe.parent
        actual = probe.resolve()
        try:
            actual.relative_to(self.workspace)
        except ValueError as exc:
            raise PermissionDenied("Path resolves through a link outside the authorized workspace") from exc
        return resolved
