from __future__ import annotations

import httpx
import json
import copy


class OllamaError(Exception):
    pass


class OllamaBrain:
    def __init__(self, base_url: str, model: str, timeout: float = 120, context_tokens: int = 4096,
                 gpu_layers: int = 99, output_tokens: int = 1024, temperature: float = 0.2):
        self.base_url, self.model, self.timeout = base_url, model, timeout
        self.context_tokens, self.gpu_layers = context_tokens, gpu_layers
        self.output_tokens, self.temperature = output_tokens, temperature

    async def status(self):
        async with httpx.AsyncClient(timeout=5) as client:
            try:
                response = await client.get(f"{self.base_url}/api/tags")
                response.raise_for_status()
                models = response.json().get("models", [])
                return {"online": True, "model": self.model,
                        "installed": any(m.get("name") == self.model for m in models),
                        "models": [m.get("name") for m in models]}
            except (httpx.HTTPError, ValueError) as exc:
                return {"online": False, "model": self.model, "installed": False, "error": str(exc)}

    async def ensure_model(self, on_progress=None):
        status = await self.status()
        if not status["online"]:
            raise OllamaError(f"Ollama is unavailable at {self.base_url}: {status.get('error', 'server offline')}")
        if status["installed"]:
            return status
        if on_progress:
            on_progress({"status": "pulling manifest", "model": self.model})
        timeout = httpx.Timeout(connect=10, read=None, write=30, pool=10)
        async with httpx.AsyncClient(timeout=timeout) as client:
            try:
                async with client.stream("POST", f"{self.base_url}/api/pull",
                                         json={"name": self.model, "stream": True}) as response:
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        if not line:
                            continue
                        try:
                            item = json.loads(line)
                        except ValueError as exc:
                            raise OllamaError("Ollama pull returned malformed progress data") from exc
                        if on_progress:
                            on_progress(item)
                        if item.get("error"):
                            raise OllamaError(item["error"])
            except (httpx.HTTPError, OSError) as exc:
                raise OllamaError(f"Model pull failed: {exc}") from exc
        status = await self.status()
        if not status["installed"]:
            raise OllamaError("Ollama pull ended, but the requested model is still not installed")
        return status

    async def chat(self, messages, tools, *, on_delta=None):
        payload = {"model": self.model, "messages": messages, "tools": tools,
                   "stream": on_delta is not None, "keep_alive": "5m",
                   "options": {"num_ctx": self.context_tokens, "num_gpu": self.gpu_layers,
                               "num_batch": 128, "num_predict": self.output_tokens,
                               "temperature": self.temperature}}
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                if on_delta is None:
                    response = await client.post(f"{self.base_url}/api/chat", json=payload)
                    response.raise_for_status()
                    data = response.json()
                    message = data.get("message")
                    metrics = {key: data.get(key) for key in (
                        "total_duration", "load_duration", "prompt_eval_count",
                        "prompt_eval_duration", "eval_count", "eval_duration") if data.get(key) is not None}
                else:
                    content_parts, tool_calls, message, metrics = [], [], None, {}
                    async with client.stream("POST", f"{self.base_url}/api/chat", json=payload) as response:
                        response.raise_for_status()
                        async for line in response.aiter_lines():
                            if not line:
                                continue
                            try:
                                chunk = json.loads(line)
                            except ValueError as exc:
                                raise OllamaError("Ollama returned malformed streaming data") from exc
                            delta = chunk.get("message", {})
                            content = delta.get("content") or ""
                            if content:
                                content_parts.append(content)
                                on_delta(content)
                            if delta.get("tool_calls"):
                                tool_calls.extend(delta["tool_calls"])
                            if chunk.get("done"):
                                metrics = {key: chunk.get(key) for key in (
                                    "total_duration", "load_duration", "prompt_eval_count",
                                    "prompt_eval_duration", "eval_count", "eval_duration") if chunk.get(key) is not None}
                                message = {"role": "assistant", "content": "".join(content_parts)}
                                if tool_calls:
                                    message["tool_calls"] = tool_calls
                                break
                if not isinstance(message, dict):
                    raise OllamaError("Ollama returned no message object")
                if metrics:
                    message["metrics"] = metrics
                return message
            except (httpx.HTTPError, ValueError) as exc:
                raise OllamaError(str(exc)) from exc

    async def chat_structured(self, messages, tools, *, on_delta=None, required_names=None, constraints=None):
        """Validated JSON tool-call adapter for models that narrate instead of emitting tool_calls."""
        functions = [tool.get("function", {}) for tool in tools]
        names = [item.get("name") for item in functions if item.get("name")]
        if not names:
            raise OllamaError("Structured tool adapter received no allowed tools")
        mandatory = [name for name in (required_names or []) if name in names]
        allowed_names = mandatory or names
        kind_values = ["tool"] if mandatory else ["tool", "final"]
        response_schema = {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": kind_values},
                "tool_name": {"type": "string", "enum": allowed_names if mandatory else ["", *names]},
                "arguments": {"type": "object", "additionalProperties": True},
                "content": {"type": "string"},
            },
            "required": ["kind", "tool_name", "arguments", "content"],
            "additionalProperties": False,
        }
        if len(mandatory) == 1:
            target = next((item for item in functions if item.get("name") == mandatory[0]), None)
            if target:
                args_schema = copy.deepcopy(target.get("parameters", {"type": "object"}))
                for field, rule in (constraints or {}).items():
                    if field in args_schema.get("properties", {}):
                        rule = dict(rule)
                        required = rule.pop("required", False)
                        args_schema["properties"][field].update(rule)
                        if required and field not in args_schema.setdefault("required", []):
                            args_schema["required"].append(field)
                response_schema["properties"]["arguments"] = args_schema
        catalog = [{"name": item["name"], "description": item.get("description", ""),
                    "parameters": item.get("parameters", {})} for item in functions
                   if not mandatory or item.get("name") in mandatory]
        instruction = (
            "You are in structured action mode. Return exactly one object matching the required JSON schema. "
            "Choose kind=tool to execute one listed function; tool_name must match exactly and arguments must "
            "match its parameters. Choose kind=final only when the user's required actions have actually run. "
            "Never imitate a tool call in prose or claim an action ran without a tool result. Tool catalog: "
            + json.dumps(catalog, ensure_ascii=False)
        )
        if mandatory:
            instruction += (" Mandatory next action: call one of these not-yet-completed functions: "
                            + ", ".join(mandatory) + ". A final answer is not allowed yet.")
        request_messages = [messages[0], {"role": "system", "content": instruction}, *messages[1:]]
        payload = {"model": self.model, "messages": request_messages, "stream": False,
                   "format": response_schema, "think": False, "keep_alive": "5m",
                   "options": {"num_ctx": self.context_tokens, "num_gpu": self.gpu_layers,
                               "num_batch": 128, "num_predict": self.output_tokens,
                               "temperature": 0.0}}
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                response = await client.post(f"{self.base_url}/api/chat", json=payload)
                response.raise_for_status()
                data = response.json()
                raw = data.get("message", {}).get("content", "")
                action = json.loads(raw)
                if set(action) != {"kind", "tool_name", "arguments", "content"}:
                    raise ValueError("Unexpected structured action fields")
                if action["kind"] == "tool":
                    if action["tool_name"] not in names or not isinstance(action["arguments"], dict):
                        raise ValueError("Tool name or arguments failed adapter validation")
                    message = {"role": "assistant", "content": action["content"],
                               "tool_calls": [{"function": {"name": action["tool_name"],
                                                              "arguments": action["arguments"]}}]}
                elif action["kind"] == "final" and action["tool_name"] == "":
                    message = {"role": "assistant", "content": action["content"]}
                else:
                    raise ValueError("Invalid structured action kind/name combination")
                metrics = {key: data.get(key) for key in (
                    "total_duration", "load_duration", "prompt_eval_count",
                    "prompt_eval_duration", "eval_count", "eval_duration") if data.get(key) is not None}
                if metrics:
                    message["metrics"] = metrics
                if on_delta and message.get("content"):
                    on_delta(message["content"])
                return message
            except (httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
                raise OllamaError(f"Structured JSON action was malformed or rejected: {exc}") from exc
