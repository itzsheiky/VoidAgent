from pathlib import Path
import asyncio

import pytest

from voidagent.memory.store import ConversationStore
from voidagent.agent.orchestrator import (ordered_required_tools, required_source_count,
                                          requested_output_path, required_tools_for,
                                          research_evidence_gaps, tools_for_intent)
from voidagent.agent.orchestrator import Agent
from voidagent.brains.ollama import OllamaBrain
from voidagent.permissions.policy import PermissionDenied, PermissionPolicy
from voidagent.tools.registry import ToolError, ToolRegistry, evaluate
from voidagent.tools.browser import BrowserRuntime
from voidagent.agent.verifier import TaskVerifier


def test_calculator_evaluates_only_basic_arithmetic():
    assert evaluate("(2 + 3) * 4 ** 2") == 80
    with pytest.raises(ToolError):
        evaluate("__import__('os').getcwd()")


def test_workspace_tools_read_write_and_reject_escape(tmp_path: Path):
    policy = PermissionPolicy(tmp_path)
    tools = ToolRegistry(policy)
    out = tools.execute("files_write", {"path": "note.txt", "content": "verified"})
    assert Path(out["path"]).read_text(encoding="utf-8") == "verified"
    assert tools.execute("files_read", {"path": "note.txt"})["content"] == "verified"
    with pytest.raises(PermissionDenied):
        policy.workspace_path("../outside.txt")
    with pytest.raises(ToolError, match="outside"):
        tools.execute("files_read", {"path": "../outside.txt"})
    with pytest.raises(ToolError):
        tools.execute("files_read", {"path": "note.txt", "unexpected": True})


def test_calculator_reports_division_by_zero_as_tool_error(tmp_path: Path):
    tools = ToolRegistry(PermissionPolicy(tmp_path))
    with pytest.raises(ToolError, match="ZeroDivisionError"):
        tools.execute("calculator_evaluate", {"expression": "1 / 0"})


def test_browser_scroll_reports_actual_movement(tmp_path: Path, monkeypatch):
    browser = BrowserRuntime(tmp_path)
    class Page:
        url = 'https://example.com/long-page'
        position = 100
        def evaluate(self, _script, amount):
            before = self.position
            self.position = max(0, min(400, before + amount))
            return {'before': before, 'after': self.position}
    browser.page = Page()
    monkeypatch.setattr(browser, '_ensure', lambda: None)
    monkeypatch.setattr(browser, '_call', lambda method, *args: method(*args))
    assert browser.scroll(300)['scroll_delta'] == 300
    end = browser.scroll(300)
    assert end['scroll_delta'] == 0
    assert end['performed'] is False
    browser.executor.shutdown(wait=True)


def test_workspace_tools_reject_symlink_escape(tmp_path: Path):
    outside = tmp_path.parent / (tmp_path.name + "-outside")
    outside.mkdir(exist_ok=True)
    link = tmp_path / "escape"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks unavailable")
    with pytest.raises(PermissionDenied):
        PermissionPolicy(tmp_path).workspace_path("escape/secret.txt")


def test_conversation_history_persists_and_orders(tmp_path: Path):
    db = tmp_path / "history.sqlite3"
    ConversationStore(db).add("session-a", "user", "first")
    ConversationStore(db).add("session-a", "assistant", "second")
    assert ConversationStore(db).history("session-a") == [
        {"role": "user", "content": "first"},
        {"role": "assistant", "content": "second"},
    ]


def test_file_management_and_memory(tmp_path: Path):
    policy = PermissionPolicy(tmp_path / "workspace")
    policy.workspace.mkdir()
    store = ConversationStore(tmp_path / "data" / "history.sqlite3")
    tools = ToolRegistry(policy, store, approval=lambda _tool, _args: True)
    tools.execute("files_write", {"path": "source.txt", "content": "project alpha"})
    tools.execute("files_copy", {"source": "source.txt", "destination": "copy.txt"})
    tools.execute("files_rename", {"path": "copy.txt", "new_name": "renamed.txt"})
    assert tools.execute("files_search", {"query": "alpha", "content": True})["matches"]
    tools.execute("files_archive", {"path": ".", "archive": "workspace.zip"})
    assert (policy.workspace / "workspace.zip").is_file()
    tools.execute("memory_store", {"key": "preferred editor", "value": "VS Code"})
    assert tools.execute("memory_search", {"query": "editor"})["items"][0]["value"] == "VS Code"
    with pytest.raises(ToolError, match="secret"):
        tools.execute("memory_store", {"key": "secret", "value": "something"})


def test_destructive_file_tools_require_approval(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    tools = ToolRegistry(PermissionPolicy(workspace))
    with pytest.raises(ToolError, match="approval"):
        tools.execute("files_delete", {"path": "note.txt"})
    (workspace / "note.txt").write_text("keep", encoding="utf-8")
    assert tools.execute("files_read", {"path": "note.txt"})["content"] == "keep"


def test_agent_intent_guard_requires_requested_verification_steps():
    prompt = "Research quantum computing from three sources, write a report to outputs/report.md, save it, and read it back to verify its contents."
    expected = required_tools_for(prompt)
    assert {"research_search", "research_compare", "files_write", "files_read"} <= expected
    tools = tools_for_intent(prompt)
    assert {"research_search", "research_compare", "files_write", "files_read"} <= tools
    assert "memory_search" not in tools
    assert ordered_required_tools(prompt) == ["research_search", "research_compare", "files_write", "files_read"]
    assert requested_output_path(prompt) == "outputs/report.md"
    assert required_source_count(prompt) == 3


def test_agent_falls_back_to_validated_json_after_narrated_native_action(tmp_path: Path):
    class UnreliableBrain:
        async def chat(self, *_args, **_kwargs):
            return {"role": "assistant", "content": "I will call calculator_evaluate now."}

        async def chat_structured(self, messages, _tools, **_kwargs):
            if any(item.get("role") == "tool" for item in messages):
                return {"role": "assistant", "content": "The verified result is 42."}
            return {"role": "assistant", "content": "", "tool_calls": [{"function": {
                "name": "calculator_evaluate", "arguments": {"expression": "6 * 7"}}}]}

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = ConversationStore(tmp_path / "data.sqlite3")
    registry = ToolRegistry(PermissionPolicy(workspace), store)
    events = []
    agent = Agent(UnreliableBrain(), registry, store)
    result = asyncio.run(agent.run("Use the calculator tool to calculate 6 * 7.", on_event=events.append))
    assert "42" in result
    assert any(event.get("type") == "adapter" and event.get("mode") == "validated-json" for event in events)
    tool = next(event for event in events if event.get("type") == "tool")
    assert tool["outcome"]["verification"]["verified"] is True


def test_research_search_uses_topic_words_and_rejects_unrelated_results(monkeypatch):
    browser = BrowserRuntime(Path("."))
    returned = [
        {"title": "Quantum computing explained", "url": "https://example.org/qc", "snippet": "Quantum computers use qubits."},
        {"title": "National Park documents", "url": "https://example.org/park", "snippet": "Projects and public notices."},
    ]
    monkeypatch.setattr(browser, "search", lambda query: {"query": query, "results": returned})
    result = browser.search_relevant(
        "quantum computing research institutions official technical reports 2024 2025 NIST MIT Stanford"
    )
    assert result["query"] == "quantum computing"
    assert [row["url"] for row in result["results"]] == ["https://example.org/qc"]


def test_research_compare_verifier_requires_distinct_successful_sources(tmp_path: Path):
    verifier = TaskVerifier(PermissionPolicy(tmp_path))
    repeated = {"sources": [
        {"source_url": "https://example.org", "http_status": 200, "excerpt": "One"},
        {"source_url": "https://example.org", "http_status": 200, "excerpt": "Same page"},
    ]}
    assert verifier.check("research_compare", {}, repeated)["verified"] is False


def test_research_report_requires_exact_titles_urls_and_retrieved_quotes():
    source = {"title": "Quantum computing explained", "source_url": "https://example.org/qc",
              "excerpt": "Quantum computing uses quantum bits called qubits. The page explains their behavior."}
    report = ('## Quantum computing explained\nhttps://example.org/qc\n'
              '“Quantum computing uses quantum bits called qubits.”')
    assert research_evidence_gaps(report, [source]) == []
    gaps = research_evidence_gaps("An unsupported claim with URL https://example.org/qc", [source])
    assert gaps and any("Quantum computing uses quantum bits called qubits." in gap for gap in gaps)
