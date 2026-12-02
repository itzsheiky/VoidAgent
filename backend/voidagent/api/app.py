from __future__ import annotations

import asyncio
import json
import threading
import uuid
import time
import re
from datetime import datetime,timezone
from pathlib import Path

import psutil
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from voidagent.agent.orchestrator import Agent
from voidagent.brains.ollama import OllamaBrain, OllamaError
from voidagent.brains.ollama_service import ManagedOllamaService
from voidagent.config import Settings
from voidagent.memory.store import ConversationStore
from voidagent.permissions.policy import PermissionPolicy
from voidagent.tools.registry import ToolRegistry


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt: str = Field(min_length=1, max_length=20_000)
    session: str = Field(default="default", min_length=1, max_length=100)
    mode: str = Field(default="Auto", pattern=r"^(Auto|Fast|Smart|Deep)$")
    tool: str | None = Field(default=None, max_length=80)
    arguments: dict = Field(default_factory=dict)
    images: list[str] = Field(default_factory=list, max_length=1)


class ApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approved: bool


class ApprovalBroker:
    def __init__(self, loop, emit):
        self.loop, self.emit = loop, emit
        self.lock = threading.Lock()
        self.pending: dict[str, tuple[threading.Event, list[bool]]] = {}

    def approve(self, tool, arguments):
        approval_id = uuid.uuid4().hex
        event, decision = threading.Event(), []
        with self.lock:
            self.pending[approval_id] = (event, decision)
        self.loop.call_soon_threadsafe(self.emit, {
            "type": "approval_required", "id": approval_id,
            "tool": tool.name, "arguments": arguments.model_dump(),
        })
        event.wait(timeout=120)
        with self.lock:
            self.pending.pop(approval_id, None)
        return bool(decision and decision[0])

    def resolve(self, approval_id: str, approved: bool):
        with self.lock:
            item = self.pending.get(approval_id)
            if item is None:
                return False
            event, decision = item
            decision.append(approved)
            event.set()
            return True

    def cancel(self):
        with self.lock:
            for event, decision in self.pending.values():
                decision.append(False)
                event.set()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.load()
    app = FastAPI(title="VoidAgent", docs_url=None, redoc_url=None)
    app.mount("/assets", StaticFiles(directory=Path(__file__).resolve().parents[3] / "frontend"), name="assets")
    store = ConversationStore(settings.database)
    policy = PermissionPolicy(settings.workspace)
    brain = OllamaBrain(settings.ollama_url, settings.model, settings.request_timeout,
                        settings.context_tokens, settings.gpu_layers,
                        settings.output_tokens, settings.temperature)
    service = ManagedOllamaService(settings)
    app.state.active_tasks = {}
    app.state.approval_brokers = {}
    app.state.inference_lock = asyncio.Semaphore(1)
    app.state.model_pull = {"state": "pending", "model": settings.model}
    app.state.shared_tools = ToolRegistry(policy, store)
    app.state.registries = {}

    async def check_local_model():
        app.state.model_pull = {"state": "checking", "model": settings.model}
        try:
            await asyncio.to_thread(service.ensure_running)
            current = await brain.status()
            app.state.model_pull = {"state": "ready" if current['installed'] else "missing",
                                    "model": settings.model}
        except (OllamaError, RuntimeError) as exc:
            app.state.model_pull = {"state": "error", "model": settings.model, "error": str(exc)}

    @app.on_event("startup")
    async def begin_model_check():
        app.state.model_job = asyncio.create_task(check_local_model())

    @app.get("/")
    async def index():
        return FileResponse(Path(__file__).resolve().parents[3] / "frontend" / "index.html")

    @app.get("/api/status")
    async def status():
        ollama = await brain.status()
        vm = psutil.virtual_memory()
        return {"ollama": ollama, "model_pull": app.state.model_pull, "workspace": str(settings.workspace),
                "context_tokens": settings.context_tokens, "gpu_layers_requested": settings.gpu_layers,
                "output_tokens": settings.output_tokens,
                "ram_total": vm.total, "ram_available": vm.available,
                "cpu_percent": psutil.cpu_percent(interval=0.1)}

    @app.post("/api/chat")
    async def chat(request: ChatRequest):
        if request.images:
            import base64
            try:
                if len(request.images[0]) > 8_000_000:
                    raise ValueError('Image limit is 6 MB')
                raw = base64.b64decode(request.images[0], validate=True)
                if not (raw.startswith(b'\x89PNG') or raw.startswith(b'\xff\xd8')):
                    raise ValueError('Only PNG and JPEG images are supported')
            except Exception as exc:
                raise HTTPException(400, str(exc))
        from voidagent.agent.fast import direct_action
        quick_action = (request.tool, request.arguments) if request.tool else direct_action(request.prompt)
        use_quick_action = bool(quick_action and (request.tool or request.mode in {'Auto', 'Fast'}))
        status_result = None
        if not use_quick_action:
            status_result = await brain.status()
            if not status_result["online"]:
                raise HTTPException(503, f"Ollama is unavailable: {status_result.get('error', '')}")
            if not status_result["installed"]:
                raise HTTPException(503, f"Configured model is not installed: {settings.model}. A download requires your approval; no fallback is used.")
        task_id, queue = uuid.uuid4().hex, asyncio.Queue()
        task_started=time.perf_counter()
        ledger=[]
        def record(status):
            with store._connect() as db:
                db.execute('INSERT INTO ui_tasks(id,title,status,started,duration_ms,tools) VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET status=excluded.status,duration_ms=excluded.duration_ms,tools=excluded.tools',
                           (task_id,request.prompt[:100],status,datetime.now(timezone.utc).isoformat(),round((time.perf_counter()-task_started)*1000,1),json.dumps(ledger)))
        def emit(event):
            if event.get('type')=='tool':
                out=event.get('outcome',{})
                ledger.append({'tool':event.get('name'),'status':out.get('status','Unverified result'),'duration_ms':out.get('duration_ms',0)})
            queue.put_nowait(event)
        record('Pending')
        loop = asyncio.get_running_loop()
        broker = ApprovalBroker(loop, queue.put_nowait)
        app.state.approval_brokers[task_id] = broker
        registry = ToolRegistry(policy, store, broker.approve)
        registry.browser = app.state.shared_tools.browser
        app.state.registries[task_id] = registry
        async def run_serially():
            if app.state.inference_lock.locked():
                queue.put_nowait({"type": "queued", "message": "Waiting for the local model to be free…"})
            async with app.state.inference_lock:
                record('Running')
                if use_quick_action:
                    from voidagent.execution import execute_verified
                    name, arguments = quick_action
                    queue.put_nowait({"type": "stage", "state": "executing", "mode": "Fast", "tool": name})
                    outcome = await asyncio.to_thread(execute_verified, registry, name, arguments)
                    emit({"type": "tool", "name": name, "arguments": arguments, "outcome": outcome, "step": 1})
                    return f"{outcome['status']}: {outcome['evidence']}\n{json.dumps(outcome.get('result'), ensure_ascii=False)}"
                from voidagent.preferences import load as load_preferences
                routes = load_preferences(settings.home)
                route_name = (routes.get('vision_model') if request.images else
                              routes.get('coding_model') if re.search(r'\b(code|coding|debug|build|test|repository|program)\b', request.prompt, re.I) else None)
                route_name = route_name or brain.model
                if route_name not in status_result.get('models', []):
                    raise RuntimeError('Configured local model route is not installed; no fallback or download was used')
                route_brain = brain if route_name == brain.model else OllamaBrain(
                    settings.ollama_url, route_name, settings.request_timeout,
                    brain.context_tokens, settings.gpu_layers, settings.output_tokens, brain.temperature)
                agent = Agent(route_brain, registry, store, 24 if request.mode == "Deep" else settings.max_steps)
                return await agent.run(request.prompt, request.session,
                                       emit, images=request.images)
        task = asyncio.create_task(run_serially())
        app.state.active_tasks[task_id] = task

        async def events():
            yield f"data: {json.dumps({'type': 'started', 'task_id': task_id})}\n\n"
            try:
                while not task.done() or not queue.empty():
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=0.5)
                        yield f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"
                    except asyncio.TimeoutError:
                        continue
                try:
                    result = task.result()
                    if any(r['status']=='Failed' for r in ledger) or result.startswith(('Failed','Partial success','I reached','Ollama request failed')):
                        record('Failed')
                    elif ledger and all(r['status']=='Verified success' for r in ledger):
                        record('Verified success')
                    elif any(r['status']=='Cancelled' for r in ledger):
                        record('Cancelled')
                    else:
                        record('Unverified result')
                    yield f"data: {json.dumps({'type': 'complete', 'result': result}, ensure_ascii=False)}\n\n"
                except asyncio.CancelledError:
                    record('Cancelled')
                    yield f"data: {json.dumps({'type': 'cancelled'})}\n\n"
                except Exception as exc:
                    record('Failed')
                    yield f"data: {json.dumps({'type': 'error', 'message': str(exc)})}\n\n"
            finally:
                if not task.done():
                    task.cancel()
                    record('Cancelled')
                app.state.active_tasks.pop(task_id, None)
                app.state.approval_brokers.pop(task_id, None)
                registry.cancel_event.set()
                broker.cancel()
                app.state.registries.pop(task_id, None)
        return StreamingResponse(events(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.post("/api/approvals/{approval_id}")
    async def approve(approval_id: str, request: ApprovalRequest):
        for broker in list(app.state.approval_brokers.values()):
            if broker.resolve(approval_id, request.approved):
                return {"ok": True, "approved": request.approved}
        raise HTTPException(404, "Approval request expired or was already resolved")

    @app.post("/api/cancel/{task_id}")
    async def cancel(task_id: str):
        task = app.state.active_tasks.get(task_id)
        if task is None:
            raise HTTPException(404, "Task is not active")
        task.cancel()
        broker = app.state.approval_brokers.get(task_id)
        if broker:
            broker.cancel()
        registry = app.state.registries.get(task_id)
        if registry:
            registry.cancel_event.set()
        return {"ok": True}

    from voidagent.api.workspace import attach
    attach(app, settings, brain, store, policy)
    return app


app = create_app()
