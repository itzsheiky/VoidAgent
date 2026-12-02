"""Exercise the constrained JSON adapter with the exact local Qwen model and a real tool."""

import asyncio
import json

from voidagent.agent.verifier import TaskVerifier
from voidagent.brains.ollama import OllamaBrain
from voidagent.config import Settings
from voidagent.memory.store import ConversationStore
from voidagent.permissions.policy import PermissionPolicy
from voidagent.tools.registry import ToolRegistry


async def main():
    settings = Settings.load()
    brain = OllamaBrain(settings.ollama_url, settings.model, settings.request_timeout,
                        settings.context_tokens, settings.gpu_layers,
                        settings.output_tokens, settings.temperature)
    status = await brain.status()
    if not status["online"] or not status["installed"] or status["model"] != settings.model:
        raise SystemExit(f"Exact configured model is not ready: {status}")
    tools = ToolRegistry(PermissionPolicy(settings.workspace), ConversationStore(settings.database))
    schemas = tools.ollama_tools({"calculator_evaluate"})
    message = await brain.chat_structured(
        [{"role": "system", "content": "Use a tool and do not calculate mentally."},
         {"role": "user", "content": "Call calculator_evaluate with expression 17 * 23."}],
        schemas, required_names=["calculator_evaluate"],
    )
    calls = message.get("tool_calls", [])
    if len(calls) != 1 or calls[0].get("function", {}).get("name") != "calculator_evaluate":
        raise SystemExit(f"Model returned no valid constrained tool action: {message}")
    arguments = calls[0]["function"]["arguments"]
    outcome = tools.execute("calculator_evaluate", arguments)
    verification = TaskVerifier(tools.policy).check("calculator_evaluate", arguments, outcome)
    if outcome.get("result") != 391 or not verification["verified"]:
        raise SystemExit(f"Real tool execution failed verification: {outcome} {verification}")
    print(json.dumps({"model": settings.model, "adapter": "Ollama constrained JSON schema",
                      "tool": "calculator_evaluate", "arguments": arguments,
                      "result": outcome, "verification": verification,
                      "model_metrics": message.get("metrics", {})}, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
