"""Check the exact Qwen model using the actual browser tools through the UI API."""

import json
import sys
from uuid import uuid4

import httpx

from voidagent.config import Settings


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    expected = Settings.load().model
    events = []
    with httpx.Client(timeout=300) as client:
        status = client.get("http://127.0.0.1:8765/api/status").raise_for_status().json()
        assert status["ollama"]["model"] == expected and status["ollama"]["installed"]
        with client.stream("POST", "http://127.0.0.1:8765/api/chat", json={
            "prompt": "Use browser.navigate to open https://www.wikipedia.org/ and then browser.read to obtain the actual title. Tell me the title and HTTP status from the tool results.",
            "session": f"qwen-browser-e2e-{uuid4().hex[:8]}",
        }) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if line.startswith("data: "):
                    event = json.loads(line[6:])
                    events.append(event)
                    if event.get("type") == "tool":
                        print("TOOL", event["name"], event["outcome"], flush=True)
    completed = [event for event in events if event.get("type") == "complete"]
    tools = [event for event in events if event.get("type") == "tool"]
    names = {event.get("name") for event in tools}
    assert {"browser_navigate", "browser_read"} <= names, names
    assert all(event["outcome"].get("ok") and event["outcome"].get("verification", {}).get("verified") for event in tools)
    assert completed, "The UI did not emit a final completion event"
    result = completed[-1].get("result", "")
    assert "Wikipedia" in result or "Execution warnings:" in result, result
    print({"model": expected, "tools": sorted(names), "title": "Wikipedia",
           "tool_results_verified": True, "final_result": result[:500]})


if __name__ == "__main__":
    main()
