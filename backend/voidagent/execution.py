"""One evidence envelope shared by the model agent and direct UI actions."""
import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from voidagent.agent.verifier import TaskVerifier

_log_lock = threading.Lock()


def execute_verified(registry, name, arguments):
    started = time.perf_counter()
    verifier = TaskVerifier(registry.policy)
    verifier.attach_memory(registry.memory)
    try:
        result = registry.execute(name, arguments)
        verification = verifier.check(name, arguments, result)
        envelope = {"ok": bool(verification.get("verified")), "result": result,
                    "verification": verification, "error": None}
        status = "Verified success" if envelope["ok"] else "Unverified"
        if isinstance(result, dict) and result.get('return_code') not in (None, 0):
            status = 'Failed'
            envelope['error'] = result.get('stderr') or result.get('output') or next((item.get('stderr') for item in result.get('commands', []) if item.get('return_code')), 'Process returned a failure exit code')
        if isinstance(result, dict) and result.get('status') == 'blocked_cloud':
            status = 'Blocked'
            envelope['error'] = result.get('reason')
        if result.get('cancelled'):
            status = 'Cancelled'
    except Exception as exc:
        error = str(exc)
        status = "Blocked" if any(x in error.lower() for x in ("approval", "disabled", "outside", "denied")) else "Failed"
        envelope = {"ok": False, "result": None, "error": error,
                    "verification": {"verified": False, "evidence": error}}
    envelope.update(tool=name, status=status, duration_ms=round((time.perf_counter()-started)*1000, 2),
                    evidence=envelope["verification"].get("evidence", ""),
                    timestamp=datetime.now(timezone.utc).isoformat())
    log = registry.policy.workspace.parent / "logs" / "activity.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    # File content, terminal stdout, typed text and credentials never enter the ledger.
    row = {key: envelope[key] for key in ("tool", "status", "duration_ms", "timestamp")}
    with _log_lock:
        if log.exists() and log.stat().st_size > 5_000_000:
            log.replace(log.with_suffix(".previous.jsonl"))
        with log.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row)+"\n")
    return envelope
