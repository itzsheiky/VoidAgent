"""End-to-end test of the local UI API and the configured model's live tool calling."""

import json

import httpx

from voidagent.config import Settings


def main():
    settings = Settings.load()
    expected = settings.model
    events = []
    with httpx.Client(timeout=600) as client:
        status = client.get("http://127.0.0.1:8765/api/status").raise_for_status().json()
        if status["ollama"]["model"] != expected or not status["ollama"]["installed"]:
            raise SystemExit(f"UI is not using the installed configured model: {status['ollama']}")
        with client.stream("POST", "http://127.0.0.1:8765/api/chat",
                           json={"prompt": "Use the calculator tool to compute 17 * 23. Return the exact result.",
                                 "session": "api-model-tool-check"}) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if line.startswith("data: "):
                    events.append(json.loads(line[6:]))
    tools = [event for event in events if event.get("type") == "tool"]
    correct = [event for event in tools if event.get("name") == "calculator_evaluate"
               and event.get("outcome", {}).get("result", {}).get("result") == 391
               and event.get("outcome", {}).get("verification", {}).get("verified") is True]
    complete = [event for event in events if event.get("type") == "complete"]
    if not correct or not complete:
        raise SystemExit(f"Live model tool check did not pass: {events}")
    metrics = [event for event in events if event.get("type") == "model_metrics"]
    adapters = [event for event in events if event.get("type") == "adapter"]
    print({"model": expected, "tool": correct[0]["name"], "verified_result": 391,
           "streamed_text_events": sum(e.get("type") == "token" for e in events),
           "structured_adapter_used": bool(adapters),
           "inference_metrics": metrics[-1] if metrics else None,
           "task_completed": True})


if __name__ == "__main__":
    main()
