"""Ask the exact local model to read a unique persistent-memory query without writing."""

import json
from uuid import uuid4

import httpx

from voidagent.config import Settings


def main():
    settings = Settings.load()
    query = f"voidagent-e2e-no-match-{uuid4().hex}"
    events = []
    with httpx.Client(timeout=300) as client:
        status = client.get("http://127.0.0.1:8765/api/status").raise_for_status().json()
        if status["ollama"]["model"] != settings.model or not status["ollama"]["installed"]:
            raise SystemExit(f"Exact configured model is not ready: {status['ollama']}")
        with client.stream("POST", "http://127.0.0.1:8765/api/chat", json={
            "prompt": f"Use memory_search to search persistent memory for the exact query {query}. Do not store or alter any memory.",
            "session": f"qwen-memory-e2e-{uuid4().hex[:8]}",
        }) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if line.startswith("data: "):
                    events.append(json.loads(line[6:]))
    calls = [event for event in events if event.get("type") == "tool"
             and event.get("name") == "memory_search"]
    if not calls:
        raise SystemExit("Exact model did not invoke the live SQLite memory search")
    outcome = calls[-1]["outcome"]
    if not outcome.get("ok") or not outcome.get("verification", {}).get("verified"):
        raise SystemExit(f"SQLite memory lookup failed verification: {outcome}")
    if outcome.get("result", {}).get("items") != []:
        raise SystemExit("Unique test query unexpectedly matched saved memory")
    if not any(event.get("type") == "complete" for event in events):
        raise SystemExit("The UI did not emit a task completion event")
    print({"model": settings.model, "tool": "memory_search", "sqlite_query_verified": True,
           "result_count": 0, "task_complete": True})


if __name__ == "__main__":
    main()
