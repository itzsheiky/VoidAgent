"""Confirm the exact configured model streams live text through the local UI API."""

import json
from uuid import uuid4

import httpx

from voidagent.config import Settings


def main():
    settings = Settings.load()
    events = []
    with httpx.Client(timeout=300) as client:
        status = client.get("http://127.0.0.1:8765/api/status").raise_for_status().json()
        if status["ollama"]["model"] != settings.model or not status["ollama"]["installed"]:
            raise SystemExit(f"Exact configured model is not ready: {status['ollama']}")
        with client.stream("POST", "http://127.0.0.1:8765/api/chat", json={
            "prompt": "In two short sentences, explain what a GPU does.",
            "session": f"qwen-stream-e2e-{uuid4().hex[:8]}",
        }) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if line.startswith("data: "):
                    events.append(json.loads(line[6:]))
    tokens = [event.get("text", "") for event in events if event.get("type") == "token"]
    completed = [event for event in events if event.get("type") == "complete"]
    if not tokens or not completed:
        raise SystemExit(f"No streamed text or completion event received: {events}")
    print({"model": settings.model, "streamed_token_events": len(tokens),
           "characters": sum(map(len, tokens)), "completed": True})


if __name__ == "__main__":
    main()
