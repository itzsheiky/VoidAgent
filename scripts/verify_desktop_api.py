"""Ask the exact configured model to enumerate real visible Windows windows."""

import json
import sys
from uuid import uuid4

import httpx

from voidagent.config import Settings


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    settings = Settings.load()
    events = []
    with httpx.Client(timeout=300) as client:
        status = client.get("http://127.0.0.1:8765/api/status").raise_for_status().json()
        if status["ollama"]["model"] != settings.model or not status["ollama"]["installed"]:
            raise SystemExit(f"Exact configured model is not ready: {status['ollama']}")
        with client.stream("POST", "http://127.0.0.1:8765/api/chat", json={
            "prompt": "Use desktop_list_windows to enumerate the currently visible window titles. Only inspect. Do not open, close, focus, type into, or alter any window.",
            "session": f"qwen-desktop-e2e-{uuid4().hex[:8]}",
        }) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line.startswith("data: "):
                    continue
                event = json.loads(line[6:])
                events.append(event)
                if event.get("type") == "approval_required":
                    client.post(f"http://127.0.0.1:8765/api/approvals/{event['id']}",
                                json={"approved": False}).raise_for_status()
                if event.get("type") == "tool" and event.get("name") == "desktop_list_windows":
                    outcome = event.get("outcome", {})
                    rows = outcome.get("result", {}).get("windows", [])
                    print({"tool": event["name"], "ok": outcome.get("ok"),
                           "verified": outcome.get("verification", {}).get("verified"),
                           "visible_windows_count": len(rows) if isinstance(rows, list) else None})
    result = [event for event in events if event.get("type") == "tool"
              and event.get("name") == "desktop_list_windows"]
    if not result or not result[-1].get("outcome", {}).get("ok"):
        raise SystemExit("The exact model did not successfully invoke the live Windows window enumerator")
    if not result[-1]["outcome"].get("verification", {}).get("verified"):
        raise SystemExit("Window enumeration did not pass independent result verification")
    if not any(event.get("type") == "complete" for event in events):
        raise SystemExit("The UI did not emit a task completion event")


if __name__ == "__main__":
    main()
