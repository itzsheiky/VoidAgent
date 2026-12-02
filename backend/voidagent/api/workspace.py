import asyncio
import json
import os
import shutil
import subprocess
from pathlib import Path

import httpx
import psutil
from fastapi import HTTPException, Request, File, UploadFile
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict


class BrainConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = Field(min_length=1, max_length=200)
    context: int = Field(ge=1024, le=16384)
    temperature: float = Field(ge=0, le=2)


class BrainRoutes(BaseModel):
    model_config = ConfigDict(extra='forbid')
    vision_model: str | None = Field(default=None, max_length=200)
    coding_model: str | None = Field(default=None, max_length=200)


class StartupConfig(BaseModel):
    enabled: bool


class ConversationPin(BaseModel):
    model_config = ConfigDict(extra='forbid')
    session: str = Field(min_length=1, max_length=100)
    pinned: bool


class ConversationBranch(BaseModel):
    model_config = ConfigDict(extra='forbid')
    session: str = Field(min_length=1, max_length=100)
    message_id: int = Field(gt=0)


class CaptureRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    selection: str = Field(pattern=r'^(screen|window)$')
    handle: int | None = None


class MonitorRequest(BaseModel):
    enabled: bool


class FileScanRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    path: str = Field(min_length=1, max_length=2048)


class UrlScanRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    url: str = Field(min_length=1, max_length=2048)


class ScamScanRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    text: str = Field(min_length=1, max_length=50000)


class CodeScanRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    path: str = Field(default=".", min_length=1, max_length=2048)


class ThreatLookupRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    type: str = Field(pattern=r'^(hash|ip|package)$')
    query: str = Field(min_length=1, max_length=500)
    version: str | None = None


class QuarantineRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    path: str | None = None
    id: str | None = None
    reason: str = Field(default="Quarantined via user request", max_length=500)


class MonitorConfigRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    monitored_folders: list[str] | None = None
    file_exclusions: list[str] | None = None


def attach(app, settings, brain, store, policy):
    from voidagent import preferences
    from voidagent.api.liquid import attach as attach_liquid
    attach_liquid(app,settings,store,policy)
    from voidagent.protection import DownloadMonitor
    monitor = DownloadMonitor(Path.home() / 'Downloads', policy.workspace)
    app.state.download_monitor = monitor
    app.mount('/assets', StaticFiles(directory=str(settings.home / 'frontend')), name='assets')
    app.mount('/art',StaticFiles(directory=str(settings.home/'frontend'/'assets')),name='art')

    @app.middleware('http')
    async def local_origin(request: Request, call_next):
        from fastapi.responses import JSONResponse
        origin = request.headers.get('origin')
        port = request.url.port or 80
        if request.url.path.startswith('/api/') and origin and origin not in {f'http://127.0.0.1:{port}', f'http://localhost:{port}'}:
            return JSONResponse({'detail': 'Requests from another website are blocked'}, status_code=403)
        host = request.headers.get('host', '').split(':')[0]
        if host not in {'127.0.0.1', 'localhost', 'testserver'}:
            return JSONResponse({'detail': 'Untrusted host'}, status_code=403)
        return await call_next(request)

    @app.get('/api/preferences')
    async def get_preferences():
        return preferences.load(settings.home)

    @app.get('/api/conversations')
    async def conversations(query: str = ''):
        return {'conversations':store.conversations(query)}

    @app.get('/api/conversation')
    async def conversation(session: str):
        return {'session':session, 'messages':store.history(session, 200, include_ids=True)}

    @app.post('/api/conversation/branch')
    async def branch_conversation(value: ConversationBranch):
        if app.state.active_tasks:
            raise HTTPException(409, 'Finish or cancel the active task before branching')
        try:
            return store.branch_before_turn(value.session, value.message_id)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post('/api/conversations/pin')
    async def pin_conversation(value: ConversationPin):
        store.pin(value.session, value.pinned)
        return {'saved':True}

    @app.post('/api/preferences')
    async def set_preferences(value: dict):
        allowed = set(preferences.DEFAULTS)
        if set(value)-allowed-{'brain'}:
            raise HTTPException(400, 'Unknown preference')
        value.pop('brain', None)
        if 'mascot_size' in value and not 80 <= float(value['mascot_size']) <= 300:
            raise HTTPException(400, 'Mascot size must be between 80 and 300')
        if 'mascot_opacity' in value and not .2 <= float(value['mascot_opacity']) <= 1:
            raise HTTPException(400, 'Mascot opacity must be between 0.2 and 1')
        if 'voice_mode' in value and value['voice_mode'] not in {'push', 'wake', 'continuous'}:
            raise HTTPException(400, 'Invalid microphone mode')
        return preferences.save(settings.home, value)

    @app.get('/api/games')
    async def games():
        return await asyncio.to_thread(app.state.shared_tools.apps.games)

    @app.get('/api/browser-state')
    async def browser_state():
        browser = app.state.shared_tools.browser
        if browser.page is None:
            return {'running': False, 'tabs': []}
        return await asyncio.to_thread(browser.tabs)

    @app.post('/api/speak')
    async def speak(value: dict):
        text = str(value.get('text', ''))[:4000]
        if not text:
            raise HTTPException(400, 'No text to speak')
        from voidagent.voice import voice
        return await asyncio.to_thread(voice.speak, text)

    @app.post('/api/voice/listen')
    async def listen():
        from voidagent.voice import voice
        return await asyncio.to_thread(voice.listen)

    @app.get('/api/voice/status')
    async def voice_status():
        from voidagent.voice import voice
        saved = preferences.load(settings.home)
        voice.configure(saved.get('voice_device'), saved.get('voice_sensitivity', .45), saved.get('voice_speech_timeout', 12))
        return voice.status()

    @app.on_event('startup')
    async def load_speech_model():
        from voidagent.voice import voice
        await asyncio.to_thread(voice.warmup)

    @app.get('/api/voice/devices')
    async def voice_devices():
        from voidagent.voice import voice
        return await asyncio.to_thread(voice.devices)

    @app.get('/api/voice/level')
    async def voice_level():
        from voidagent.voice import voice
        return voice.level()

    @app.post('/api/voice/configure')
    async def voice_configure(value: dict):
        from voidagent.voice import voice
        try:
            saved = preferences.save(settings.home, {
                'voice_device': value.get('device'),
                'voice_sensitivity': max(.1, min(.9, float(value.get('sensitivity', .45)))),
                'voice_speech_timeout': max(3, min(45, float(value.get('speech_timeout', 12)))),
            })
            return voice.configure(saved['voice_device'], saved['voice_sensitivity'], saved['voice_speech_timeout'])
        except (TypeError, ValueError) as exc:
            raise HTTPException(400, str(exc))

    @app.get('/api/capture/windows')
    async def capture_windows():
        from voidagent.tools.desktop import DesktopRuntime
        def visible_windows():
            import pythoncom
            pythoncom.CoInitialize()
            try:
                return DesktopRuntime(policy.workspace).list_windows()
            finally:
                pythoncom.CoUninitialize()
        return await asyncio.to_thread(visible_windows)

    @app.post('/api/capture/frame')
    async def capture_one(value: CaptureRequest):
        from voidagent.capture import capture_frame
        try:
            return await asyncio.to_thread(capture_frame, value.selection, value.handle)
        except Exception as exc:
            raise HTTPException(400, str(exc))

    @app.get('/api/protection/monitor')
    async def monitor_status():
        return monitor.status()

    @app.post('/api/protection/monitor')
    async def monitor_toggle(value: MonitorRequest):
        try:
            result = await asyncio.to_thread(monitor.start if value.enabled else monitor.stop)
            if value.enabled and not result['enabled']:
                raise RuntimeError(result.get('error') or 'Downloads watcher did not start')
            preferences.save(settings.home, {'downloads_monitor': result['enabled']})
            return result
        except Exception as exc:
            raise HTTPException(400, str(exc))

    @app.on_event('startup')
    async def restore_monitor():
        if preferences.load(settings.home).get('downloads_monitor'):
            try:
                await asyncio.to_thread(monitor.start)
            except Exception:
                # Keep the app available and expose the watcher error in its status.
                pass

    @app.on_event('shutdown')
    async def stop_monitor():
        monitor.stop()

    @app.post('/api/security/scan/file')
    async def security_scan_file(req: FileScanRequest):
        from voidagent.protection import permitted_path, inspect_file
        try:
            target = permitted_path(req.path, workspace=policy.workspace, allow_system=True)
            return await asyncio.to_thread(inspect_file, target)
        except Exception as exc:
            raise HTTPException(400, str(exc))

    @app.post('/api/security/upload')
    async def security_upload(file: UploadFile = File(...)):
        import time as _t
        from voidagent.protection import inspect_file
        upload_dir = settings.home / 'data' / 'uploads'
        upload_dir.mkdir(parents=True, exist_ok=True)
        safe_name = Path(file.filename or 'upload.bin').name
        dest = upload_dir / f"{int(_t.time()*1000)}_{safe_name}"
        try:
            with dest.open('wb') as f:
                while chunk := await file.read(65536):
                    f.write(chunk)
            report = await asyncio.to_thread(inspect_file, dest)
            report['original_uploaded_filename'] = safe_name
            return report
        except Exception as exc:
            raise HTTPException(400, str(exc))

    @app.post('/api/security/upload_batch')
    async def security_upload_batch(files: list[UploadFile] = File(...)):
        import time as _t
        from voidagent.protection import inspect_file
        upload_dir = settings.home / 'data' / 'uploads'
        upload_dir.mkdir(parents=True, exist_ok=True)
        results = []
        for file in files:
            safe_name = Path(file.filename or 'upload.bin').name
            dest = upload_dir / f"{int(_t.time()*1000)}_{safe_name}"
            try:
                with dest.open('wb') as f:
                    while chunk := await file.read(65536):
                        f.write(chunk)
                report = await asyncio.to_thread(inspect_file, dest)
                report['original_uploaded_filename'] = safe_name
                results.append(report)
            except Exception as exc:
                results.append({'filename': safe_name, 'error': str(exc), 'findings': [f"Upload error: {exc}"]})
        return {'results': results, 'total_scanned': len(results)}

    @app.post('/api/security/scan/url')
    async def security_scan_url(req: UrlScanRequest):
        from voidagent.security.url_scanner import inspect_url_comprehensive
        try:
            return await asyncio.to_thread(inspect_url_comprehensive, req.url, True)
        except Exception as exc:
            raise HTTPException(400, str(exc))

    @app.post('/api/security/scan/qr')
    async def security_scan_qr(req: FileScanRequest):
        from voidagent.protection import permitted_path, decode_qr
        try:
            target = permitted_path(req.path, workspace=policy.workspace, allow_system=True)
            return await asyncio.to_thread(decode_qr, target)
        except Exception as exc:
            raise HTTPException(400, str(exc))

    @app.post('/api/security/scan/scam')
    async def security_scan_scam(req: ScamScanRequest):
        from voidagent.protection import analyze_scam_content
        try:
            return await asyncio.to_thread(analyze_scam_content, req.text)
        except Exception as exc:
            raise HTTPException(400, str(exc))

    @app.get('/api/security/system_health')
    async def security_system_health():
        from voidagent.protection import get_system_security_report
        try:
            return await asyncio.to_thread(get_system_security_report)
        except Exception as exc:
            raise HTTPException(400, str(exc))

    @app.get('/api/security/network_overview')
    async def security_network_overview():
        from voidagent.protection import get_network_security_overview
        try:
            return await asyncio.to_thread(get_network_security_overview)
        except Exception as exc:
            raise HTTPException(400, str(exc))

    @app.post('/api/security/scan/code')
    async def security_scan_code(req: CodeScanRequest):
        from voidagent.protection import scan_project_security
        try:
            p = Path(req.path)
            target = p if p.is_absolute() else (policy.workspace / p).resolve()
            return await asyncio.to_thread(scan_project_security, target)
        except Exception as exc:
            raise HTTPException(400, str(exc))

    @app.get('/api/security/threat_intel/config')
    async def security_threat_config():
        from voidagent.protection import get_public_config_status
        return get_public_config_status()

    @app.post('/api/security/threat_intel/config')
    async def security_threat_save_config(value: dict):
        from voidagent.protection import save_security_config
        try:
            return save_security_config(value)
        except Exception as exc:
            raise HTTPException(400, str(exc))

    @app.post('/api/security/threat_intel/lookup')
    async def security_threat_lookup(req: ThreatLookupRequest):
        from voidagent.protection import query_osv_package, query_virustotal_hash, query_abuseipdb
        try:
            if req.type == 'package':
                return await asyncio.to_thread(query_osv_package, req.query, req.version or 'latest')
            elif req.type == 'hash':
                return await asyncio.to_thread(query_virustotal_hash, req.query)
            elif req.type == 'ip':
                return await asyncio.to_thread(query_abuseipdb, req.query)
            raise HTTPException(400, 'Invalid lookup type')
        except Exception as exc:
            raise HTTPException(400, str(exc))

    @app.get('/api/security/quarantine')
    async def security_quarantine_list():
        from voidagent.protection import list_quarantined_files
        return {'quarantined': list_quarantined_files()}

    @app.post('/api/security/quarantine/isolate')
    async def security_quarantine_isolate(req: QuarantineRequest):
        from voidagent.protection import permitted_path, quarantine_file
        if not req.path:
            raise HTTPException(400, 'path is required to quarantine')
        try:
            target = permitted_path(req.path, workspace=policy.workspace,
                                    downloads=Path.home() / 'Downloads')
            return await asyncio.to_thread(quarantine_file, target, req.reason, ['User initiated quarantine'])
        except Exception as exc:
            raise HTTPException(400, str(exc))

    @app.post('/api/security/quarantine/restore')
    async def security_quarantine_restore(req: QuarantineRequest):
        from voidagent.protection import restore_file
        if not req.id:
            raise HTTPException(400, 'id is required to restore')
        try:
            return await asyncio.to_thread(restore_file, req.id)
        except Exception as exc:
            raise HTTPException(400, str(exc))

    @app.post('/api/security/quarantine/delete')
    async def security_quarantine_delete(req: QuarantineRequest):
        from voidagent.protection import delete_quarantined_file
        if not req.id:
            raise HTTPException(400, 'id is required to delete')
        try:
            return await asyncio.to_thread(delete_quarantined_file, req.id)
        except Exception as exc:
            raise HTTPException(400, str(exc))

    @app.get('/api/security/incidents')
    async def security_incidents():
        from voidagent.protection import list_incidents
        return {'incidents': list_incidents(100)}

    @app.get('/api/security/report')
    async def security_report(format: str = 'markdown'):
        from voidagent.protection import export_security_report
        return {'report': export_security_report(format), 'format': format}

    @app.post('/api/voice/stop')
    async def stop_voice(value: dict):
        from voidagent.voice import voice
        kind = value.get('kind')
        if kind not in (None, 'listen', 'speak'):
            raise HTTPException(400, 'Invalid voice operation')
        return {'stopped': voice.stop(kind)}

    @app.get('/api/tasks')
    async def tasks():
        return {'active': [{'id': key, 'done': task.done()} for key, task in app.state.active_tasks.items()]}

    @app.post('/api/startup')
    async def startup(value: StartupConfig):
        import winreg
        command = '"'+str(settings.home / '.venv/Scripts/pythonw.exe')+'" -m voidagent.desktop_app'
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Run') as key:
            if value.enabled:
                winreg.SetValueEx(key, 'VoidAgent', 0, winreg.REG_SZ, command)
            else:
                try:
                    winreg.DeleteValue(key, 'VoidAgent')
                except FileNotFoundError:
                    pass
        return {'enabled': value.enabled, 'entry': 'HKCU Run / VoidAgent'}

    @app.post('/api/app/restart')
    async def app_restart():
        def _do_restart():
            import time, subprocess
            time.sleep(0.5)
            launcher = settings.home / "scripts" / "launch-windows.ps1"
            subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(launcher)])
            os._exit(0)
        threading.Thread(target=_do_restart, daemon=True).start()
        return {'status': 'restarting'}

    @app.post('/api/app/shutdown')
    async def app_shutdown():
        def _do_shutdown():
            import time
            time.sleep(0.5)
            os._exit(0)
        threading.Thread(target=_do_shutdown, daemon=True).start()
        return {'status': 'shutting_down'}

    @app.get("/api/files")
    async def files(path: str = "."):
        try:
            actual = policy.workspace_path(path)
            if actual.is_file():
                if actual.stat().st_size > 200_000:
                    raise ValueError("Text viewer limit is 200 KB")
                return {"path": path, "content": actual.read_text(encoding="utf-8")}
            return {"path": path, "entries": [{"name": item.name, "directory": item.is_dir(),
                    "path": item.relative_to(policy.workspace).as_posix()} for item in actual.iterdir()][:500]}
        except Exception as exc:
            raise HTTPException(400, str(exc))

    @app.get("/api/memories")
    async def memories(query: str = ""):
        return {"items": store.search(query) if query else [], "sessions": store.sessions()[:50]}

    @app.get("/api/activity")
    async def activity():
        log = settings.home / "logs" / "activity.jsonl"
        rows = log.read_text(encoding="utf-8").splitlines()[-100:] if log.exists() else []
        return {"events": [json.loads(row) for row in reversed(rows)]}

    @app.get("/api/system")
    async def system():
        vm, battery = psutil.virtual_memory(), psutil.sensors_battery()
        gpu = []
        def query_gpu():
            try:
                result = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,memory.used,utilization.gpu,temperature.gpu",
                                         "--format=csv,noheader,nounits"], capture_output=True, text=True,
                                        timeout=3, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                return [row.strip().split(", ") for row in result.stdout.splitlines()]
            except (OSError, subprocess.TimeoutExpired):
                return []
        gpu, cpu = await asyncio.gather(asyncio.to_thread(query_gpu),
                                         asyncio.to_thread(psutil.cpu_percent, .1))
        process=psutil.Process()
        return {"cpu_percent": cpu, "ram_used": vm.used, "ram_total": vm.total,
                "gpu": gpu, "battery_percent": battery.percent if battery else None,
                "cpu_temperature":None, "process_rss":process.memory_info().rss,
                "disk": shutil.disk_usage(settings.home)._asdict(),
                "toolchains": {name: shutil.which(name) for name in ("python", "gcc", "g++", "git", "node", "dotnet", "java", "rustc", "go")}}

    @app.get("/api/brain")
    async def brain_info():
        async with httpx.AsyncClient(timeout=5) as client:
            try:
                show = await client.post(brain.base_url+"/api/show", json={"model": brain.model})
                capabilities = show.json().get("capabilities", [])
            except Exception:
                capabilities = []
        return {**await brain.status(), "capabilities": capabilities,
                "context": brain.context_tokens, "temperature": brain.temperature, "endpoint": brain.base_url,
                "routes": {key: preferences.load(settings.home).get(key) for key in ('vision_model','coding_model')}}

    @app.post('/api/brain/routes')
    async def configure_routes(value: BrainRoutes):
        installed = set((await brain.status()).get('models', []))
        if any(model and model not in installed for model in (value.vision_model, value.coding_model)):
            raise HTTPException(400, 'Only already installed local models can be selected')
        preferences.save(settings.home, value.model_dump())
        return {'saved': True, 'routes': value.model_dump()}

    @app.post("/api/brain")
    async def configure_brain(value: BrainConfig):
        if app.state.inference_lock.locked():
            raise HTTPException(409, "Wait for or cancel the active task before changing the brain")
        status = await brain.status()
        if value.model not in status.get("models", []):
            raise HTTPException(400, "Only an already installed model may be selected; no automatic model substitution")
        brain.model, brain.context_tokens, brain.temperature = value.model, value.context, value.temperature
        preferences.save(settings.home, {"brain": value.model_dump()})
        return {"saved": True, "model": brain.model}

    @app.on_event("startup")
    async def restore_brain():
        saved = preferences.load(settings.home).get("brain")
        if saved:
            value = BrainConfig(**saved)
            brain.model, brain.context_tokens, brain.temperature = value.model, value.context, value.temperature

    @app.on_event("shutdown")
    async def shutdown():
        for registry in app.state.registries.values():
            registry.cancel_event.set()
        for broker in app.state.approval_brokers.values():
            broker.cancel()
        for task in app.state.active_tasks.values():
            task.cancel()
        if app.state.shared_tools.browser.browser:
            await asyncio.to_thread(app.state.shared_tools.browser.close)
