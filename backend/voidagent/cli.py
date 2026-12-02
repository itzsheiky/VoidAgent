from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid

from voidagent.agent.orchestrator import Agent
from voidagent.brains.ollama import OllamaBrain, OllamaError
from voidagent.brains.ollama_service import ManagedOllamaService
from voidagent.config import Settings
from voidagent.memory.store import ConversationStore
from voidagent.permissions.policy import PermissionPolicy
from voidagent.tools.registry import ToolRegistry


def main():
    parser = argparse.ArgumentParser(prog="voidagent", description="Local-first bounded AI agent")
    parser.add_argument("--status", action="store_true", help="inspect Ollama availability and installed models")
    parser.add_argument("--session", default="default", help="conversation session identifier")
    parser.add_argument("--once", help="run one objective and exit")
    args = parser.parse_args()
    settings = Settings.load()
    brain = OllamaBrain(settings.ollama_url, settings.model, settings.request_timeout,
                        settings.context_tokens, settings.gpu_layers,
                        settings.output_tokens, settings.temperature)
    if args.status:
        result = asyncio.run(brain.status())
        print(json.dumps(result, indent=2))
        return 0 if result["online"] else 1
    print(f"Checking Ollama for the configured model: {settings.model}")
    try:
        service = ManagedOllamaService(settings)
        service_info = asyncio.run(asyncio.to_thread(service.ensure_running))
        print(f"VoidAgent Ollama: {service_info['endpoint']} | model store: {service_info['model_store']}")
        def pull_progress(event):
            status = event.get("status", "")
            completed, total = event.get("completed"), event.get("total")
            if isinstance(completed, int) and isinstance(total, int) and total:
                print(f"\r{status}: {completed * 100 // total}% ({completed // (1024 * 1024)} / {total // (1024 * 1024)} MiB)", end="", flush=True)
            elif status:
                print(status)
        current = asyncio.run(brain.status())
        if not current['installed']:
            if not sys.stdin.isatty() or input('Configured model is missing. Download it from Ollama now? [y/N] ').strip().casefold() != 'y':
                print('Model download was not authorized.', file=sys.stderr)
                return 2
            asyncio.run(brain.ensure_model(pull_progress))
        print("\nConfigured model is installed; no fallback model will be used.")
    except (OllamaError, RuntimeError) as exc:
        print(f"\nConfigured model unavailable: {exc}", file=sys.stderr)
        return 2
    store = ConversationStore(settings.database)
    def approve(tool, arguments):
        print(f"\nApproval required: {tool.name}")
        print(json.dumps(arguments.model_dump(), indent=2, ensure_ascii=False))
        if not sys.stdin.isatty():
            print("Denied: no interactive approval channel is available.")
            return False
        return input("Approve this exact operation? [y/N] ").strip().casefold() == "y"

    agent = Agent(brain, ToolRegistry(PermissionPolicy(settings.workspace), store, approve), store, settings.max_steps)
    session = args.session or uuid.uuid4().hex[:12]
    print(f"VoidAgent | model={settings.model} | workspace={settings.workspace}")

    def run_prompt(prompt):
        state = {"streamed": False}
        def emit(event):
            if event["type"] == "token":
                if not state["streamed"]:
                    print("\nVoidAgent> ", end="", flush=True)
                    state["streamed"] = True
                print(event["text"], end="", flush=True)
            elif event["type"] == "tool":
                print(f"\n[tool] {event['name']}: {event['outcome']}", flush=True)
        result = asyncio.run(agent.run(prompt, session, emit))
        if state["streamed"]:
            print()
        else:
            print(f"\nVoidAgent> {result}")

    if args.once:
        run_prompt(args.once)
        return 0
    print("Type /exit to quit. Tool calls are bounded to the workspace and logged in SQLite.")
    while True:
        try:
            prompt = input("\nYou> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if prompt.lower() in {"/exit", "/quit"}:
            break
        if not prompt:
            continue
        run_prompt(prompt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
