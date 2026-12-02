"""Safe, reversible quarantine system and persistent incident history logger."""
from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HOME = Path(__file__).resolve().parents[2]
QUARANTINE_DIR = HOME / 'data' / 'quarantine'
DB_PATH = HOME / 'data' / 'memory.sqlite3'

XOR_KEY = 0x5A


def _init_quarantine_db():
    QUARANTINE_DIR.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
        CREATE TABLE IF NOT EXISTS quarantined_files (
            id TEXT PRIMARY KEY,
            original_path TEXT NOT NULL,
            filename TEXT NOT NULL,
            filesize INTEGER NOT NULL,
            sha256 TEXT NOT NULL,
            quarantined_at TEXT NOT NULL,
            reason TEXT NOT NULL,
            findings_json TEXT NOT NULL
        )
        """)
        db.execute("""
        CREATE TABLE IF NOT EXISTS security_incidents (
            id TEXT PRIMARY KEY,
            timestamp TEXT NOT NULL,
            event_type TEXT NOT NULL,
            target TEXT NOT NULL,
            threat_level TEXT NOT NULL,
            findings_summary TEXT NOT NULL,
            details_json TEXT NOT NULL,
            user_action TEXT NOT NULL
        )
        """)


def log_incident(event_type: str, target: str, threat_level: str,
                 findings_summary: str, details: dict[str, Any] = None, user_action: str = 'Logged') -> str:
    """Record an incident in the persistent SQLite security ledger."""
    _init_quarantine_db()
    incident_id = str(uuid.uuid4())[:8]
    ts = datetime.now(timezone.utc).isoformat()
    with sqlite3.connect(DB_PATH) as db:
        db.execute(
            "INSERT INTO security_incidents VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (incident_id, ts, event_type, target, threat_level, findings_summary, json.dumps(details or {}), user_action)
        )
    return incident_id


def list_incidents(limit: int = 100) -> list[dict[str, Any]]:
    """Retrieve recent recorded security incidents."""
    _init_quarantine_db()
    with sqlite3.connect(DB_PATH) as db:
        rows = db.execute("SELECT id, timestamp, event_type, target, threat_level, findings_summary, details_json, user_action FROM security_incidents ORDER BY timestamp DESC LIMIT ?", (limit,)).fetchall()
    return [{
        'id': r[0],
        'timestamp': r[1],
        'event_type': r[2],
        'target': r[3],
        'threat_level': r[4],
        'findings_summary': r[5],
        'details': json.loads(r[6] or '{}'),
        'user_action': r[7]
    } for r in rows]


def quarantine_file(path: Path, reason: str, findings: list[str]) -> dict[str, Any]:
    """Isolate a file in non-executable, reversibly obfuscated storage."""
    _init_quarantine_db()
    path = path.resolve()
    if not path.is_file():
        raise ValueError(f"File to quarantine not found: {path}")

    content = path.read_bytes()
    size = len(content)
    import hashlib
    digest = hashlib.sha256(content).hexdigest()

    item_id = str(uuid.uuid4())[:12]
    quarantine_filename = f"{item_id}_{path.name}.voidquarantine"
    quarantine_target = QUARANTINE_DIR / quarantine_filename

    # Reversible obfuscation avoids an executable payload at the quarantine path.
    # This is not encryption and does not provide confidentiality.
    scrambled = bytes(b ^ XOR_KEY for b in content)
    quarantine_target.write_bytes(scrambled)

    # Make quarantine file read-only
    try:
        os.chmod(quarantine_target, 0o400)
    except Exception:
        pass

    # Remove original file
    path.unlink()

    quarantined_at = datetime.now(timezone.utc).isoformat()
    with sqlite3.connect(DB_PATH) as db:
        db.execute(
            "INSERT INTO quarantined_files VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (item_id, str(path), path.name, size, digest, quarantined_at, reason, json.dumps(findings))
        )

    log_incident('File Quarantined', str(path), 'Suspicious / Threat', reason, {'sha256': digest, 'item_id': item_id}, 'Quarantined')

    return {
        'id': item_id,
        'filename': path.name,
        'original_path': str(path),
        'size': size,
        'sha256': digest,
        'quarantined_at': quarantined_at,
        'reason': reason,
        'status': 'Quarantined and isolated'
    }


def list_quarantined_files() -> list[dict[str, Any]]:
    """List all currently isolated files in quarantine."""
    _init_quarantine_db()
    with sqlite3.connect(DB_PATH) as db:
        rows = db.execute("SELECT id, original_path, filename, filesize, sha256, quarantined_at, reason, findings_json FROM quarantined_files ORDER BY quarantined_at DESC").fetchall()
    return [{
        'id': r[0],
        'original_path': r[1],
        'filename': r[2],
        'filesize': r[3],
        'sha256': r[4],
        'quarantined_at': r[5],
        'reason': r[6],
        'findings': json.loads(r[7] or '[]')
    } for r in rows]


def restore_file(item_id: str) -> dict[str, Any]:
    """Restore a quarantined file to its original location (requires user confirmation)."""
    _init_quarantine_db()
    with sqlite3.connect(DB_PATH) as db:
        row = db.execute("SELECT original_path, filename, sha256 FROM quarantined_files WHERE id=?", (item_id,)).fetchone()
    if not row:
        raise ValueError("Quarantine record not found")

    orig_path_str, filename, expected_hash = row
    orig_path = Path(orig_path_str)
    quarantine_file_path = QUARANTINE_DIR / f"{item_id}_{filename}.voidquarantine"

    if not quarantine_file_path.is_file():
        raise ValueError(f"Quarantined data file missing: {quarantine_file_path}")

    # Read and descramble
    scrambled = quarantine_file_path.read_bytes()
    restored_bytes = bytes(b ^ XOR_KEY for b in scrambled)

    import hashlib
    if hashlib.sha256(restored_bytes).hexdigest() != expected_hash:
        raise ValueError("Cryptographic hash mismatch during quarantine restoration")

    if orig_path.exists():
        raise FileExistsError(f'Restore destination already exists: {orig_path}')
    orig_path.parent.mkdir(parents=True, exist_ok=True)
    orig_path.write_bytes(restored_bytes)

    # Clean up quarantine file and record
    try:
        os.chmod(quarantine_file_path, 0o600)
    except Exception:
        pass
    quarantine_file_path.unlink()

    with sqlite3.connect(DB_PATH) as db:
        db.execute("DELETE FROM quarantined_files WHERE id=?", (item_id,))

    log_incident('File Restored', str(orig_path), 'Informational', 'File restored from quarantine by user', {'item_id': item_id}, 'Restored')

    return {
        'id': item_id,
        'restored_to': str(orig_path),
        'status': 'Restored successfully'
    }


def delete_quarantined_file(item_id: str) -> dict[str, Any]:
    """Remove a quarantined file; filesystem recovery is outside this guarantee."""
    _init_quarantine_db()
    with sqlite3.connect(DB_PATH) as db:
        row = db.execute("SELECT filename, original_path FROM quarantined_files WHERE id=?", (item_id,)).fetchone()
    if not row:
        raise ValueError("Quarantine record not found")

    filename, orig_path = row
    quarantine_file_path = QUARANTINE_DIR / f"{item_id}_{filename}.voidquarantine"

    if quarantine_file_path.is_file():
        try:
            os.chmod(quarantine_file_path, 0o600)
        except Exception:
            pass
        quarantine_file_path.unlink()

    with sqlite3.connect(DB_PATH) as db:
        db.execute("DELETE FROM quarantined_files WHERE id=?", (item_id,))

    log_incident('File Deleted', orig_path, 'Informational', 'Permanently removed from quarantine', {'item_id': item_id}, 'Deleted')

    return {'id': item_id, 'deleted': True, 'status': 'Removed from quarantine'}


def export_security_report(format: str = 'markdown') -> str:
    """Generate comprehensive security audit report in Markdown or JSON format."""
    incidents = list_incidents(50)
    quarantine_items = list_quarantined_files()

    if format == 'json':
        return json.dumps({
            'generated_at': datetime.now(timezone.utc).isoformat(),
            'total_incidents': len(incidents),
            'quarantined_files_count': len(quarantine_items),
            'incidents': incidents,
            'quarantined_items': quarantine_items
        }, indent=2)

    # Markdown format
    lines = [
        "# VoidAgent Cyber Security & Threat Intelligence Report",
        f"*Generated on: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}*",
        "",
        "## Executive Summary",
        f"- **Total Security Incidents Logged:** {len(incidents)}",
        f"- **Active Quarantined Threats:** {len(quarantine_items)}",
        "",
        "## Quarantined Items",
    ]

    if not quarantine_items:
        lines.append("*No files currently in quarantine.*")
    else:
        for q in quarantine_items:
            lines.append(f"### `{q['filename']}`")
            lines.append(f"- **Original Location:** `{q['original_path']}`")
            lines.append(f"- **Quarantined At:** {q['quarantined_at']}")
            lines.append(f"- **SHA-256:** `{q['sha256']}`")
            lines.append(f"- **Reason:** {q['reason']}")
            lines.append("")

    lines.extend([
        "## Recent Security Incidents",
        "| Timestamp | Event | Target | Threat Level | Findings |",
        "| --- | --- | --- | --- | --- |"
    ])

    for inc in incidents[:25]:
        lines.append(f"| {inc['timestamp'][:19]} | {inc['event_type']} | `{Path(inc['target']).name}` | {inc['threat_level']} | {inc['findings_summary'][:60]} |")

    lines.extend([
        "",
        "---",
        "*Report compiled by VoidAgent Personal Cyber Protection. All analyses performed locally without executing untrusted code.*"
    ])

    return "\n".join(lines)
