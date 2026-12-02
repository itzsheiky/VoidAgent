from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class StrictArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CalculatorArgs(StrictArgs):
    expression: str = Field(min_length=1, max_length=256)


class FilesReadArgs(StrictArgs):
    path: str = Field(min_length=1, max_length=1024)


class FilesListArgs(StrictArgs):
    path: str = Field(default=".", max_length=1024)


class FilesWriteArgs(StrictArgs):
    path: str = Field(min_length=1, max_length=1024)
    content: str = Field(max_length=100_000)


class FilesPairArgs(StrictArgs):
    source: str = Field(min_length=1, max_length=1024)
    destination: str = Field(min_length=1, max_length=1024)


class FilesRenameArgs(StrictArgs):
    path: str = Field(min_length=1, max_length=1024)
    new_name: str = Field(min_length=1, max_length=255)


class FilesSearchArgs(StrictArgs):
    query: str = Field(min_length=1, max_length=500)
    content: bool = False
    limit: int = Field(default=50, ge=1, le=200)


class FilesArchiveArgs(StrictArgs):
    path: str = Field(min_length=1, max_length=1024)
    archive: str = Field(min_length=1, max_length=1024)


class FilesDeleteArgs(StrictArgs):
    path: str = Field(min_length=1, max_length=1024)


class TerminalExecuteArgs(StrictArgs):
    command: str = Field(min_length=1, max_length=4000)
    timeout_seconds: int = Field(default=30, ge=1, le=60)


class BrowserNavigateArgs(StrictArgs):
    url: str = Field(min_length=8, max_length=2048)


class BrowserSearchArgs(StrictArgs):
    query: str = Field(min_length=2, max_length=500)


class ProtectionFileArgs(StrictArgs):
    path: str = Field(min_length=1, max_length=1024)


class DefenderScanArgs(ProtectionFileArgs):
    allow_cloud: bool = False


class UrlCheckArgs(StrictArgs):
    url: str = Field(min_length=1, max_length=2048)


class BrowserClickArgs(StrictArgs):
    role: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=300)


class BrowserFillArgs(StrictArgs):
    label: str = Field(min_length=1, max_length=300)
    value: str = Field(max_length=4000)


class BrowserScrollArgs(StrictArgs):
    amount: int = Field(default=600, ge=-5000, le=5000)


class BrowserScreenshotArgs(StrictArgs):
    path: str = Field(default="browser.png", min_length=1, max_length=1024)


class BrowserTabArgs(StrictArgs):
    index: int = Field(ge=0, le=9)


class ResearchCompareArgs(StrictArgs):
    urls: list[str] = Field(min_length=2, max_length=5)


class DesktopApplicationArgs(StrictArgs):
    name: str = Field(min_length=1, max_length=200)


class ExtractArgs(StrictArgs):
    archive: str = Field(min_length=1, max_length=1024)
    destination: str = Field(min_length=1, max_length=1024)


class CodeRunArgs(StrictArgs):
    path: str = Field(min_length=1, max_length=1024)
    language: str = Field(pattern=r"^(python|c|cpp)$")


class CodeRevisionArgs(StrictArgs):
    path: str = Field(min_length=1, max_length=1024)


class CodeRollbackArgs(CodeRevisionArgs):
    revision: str = Field(pattern=r'^[0-9a-f]{32}$')


class MediaArgs(StrictArgs):
    action: str = Field(pattern=r"^(status|play|pause|resume|next|mute|unmute|volume_up|volume_down)$")


class WindowActionArgs(StrictArgs):
    title: str = Field(min_length=1, max_length=300)
    action: str = Field(pattern=r"^(minimize|maximize|restore|focus)$")


class DesktopWindowArgs(StrictArgs):
    title: str = Field(min_length=1, max_length=300)


class DesktopTypeArgs(DesktopWindowArgs):
    text: str = Field(max_length=4000)


class SystemInfoArgs(StrictArgs):
    pass


class MemorySearchArgs(StrictArgs):
    query: str = Field(min_length=1, max_length=500)
    limit: int = Field(default=10, ge=1, le=50)


class MemoryStoreArgs(StrictArgs):
    key: str = Field(min_length=1, max_length=100)
    value: str = Field(min_length=1, max_length=4000)


class MemoryKeyArgs(StrictArgs):
    key: str = Field(min_length=1,max_length=100)


class ScamAnalyzeArgs(StrictArgs):
    text: str = Field(min_length=3, max_length=10000)


class CodeAuditArgs(StrictArgs):
    path: str = Field(default=".", min_length=1, max_length=1024)


class ThreatIntelLookupArgs(StrictArgs):
    query: str = Field(min_length=3, max_length=500)


class QuarantineArgs(StrictArgs):
    path: str = Field(min_length=1, max_length=1024)
    reason: str = Field(default="Quarantined via security assistant", max_length=500)


class SecurityReportArgs(StrictArgs):
    format: str = Field(default="markdown", pattern=r"^(markdown|json)$")


class Tool:
    def __init__(self, name: str, description: str, schema: type[BaseModel], handler, risk="routine"):
        self.name, self.description, self.schema, self.handler, self.risk = name, description, schema, handler, risk

    def ollama_schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.schema.model_json_schema(),
            },
        }
