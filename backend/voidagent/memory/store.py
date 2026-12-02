from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path


class ConversationStore:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY, session TEXT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, created_at TEXT NOT NULL)")
            db.execute("CREATE INDEX IF NOT EXISTS idx_messages_session_id ON messages(session, id)")
            db.execute("CREATE TABLE IF NOT EXISTS memories (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS conversation_meta (session TEXT PRIMARY KEY, pinned INTEGER NOT NULL DEFAULT 0)")
            existing={row[1] for row in db.execute('PRAGMA table_info(conversation_meta)')}
            for name,definition in [('title','TEXT'),('archived','INTEGER NOT NULL DEFAULT 0')]:
                if name not in existing:
                    db.execute(f'ALTER TABLE conversation_meta ADD COLUMN {name} {definition}')
            db.execute('CREATE TABLE IF NOT EXISTS ui_tasks (id TEXT PRIMARY KEY, title TEXT, status TEXT, started TEXT, duration_ms REAL, tools TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS memory_trash (id INTEGER PRIMARY KEY, key TEXT, value TEXT, updated_at TEXT)')

    def _connect(self):
        return sqlite3.connect(self.path)

    def add(self, session: str, role: str, content: str):
        with self._connect() as db:
            db.execute("INSERT INTO messages(session, role, content, created_at) VALUES (?, ?, ?, ?)",
                       (session, role, content, datetime.now(timezone.utc).isoformat()))

    def history(self, session: str, limit: int = 20, include_ids: bool = False):
        with self._connect() as db:
            rows = db.execute("SELECT id, role, content FROM messages WHERE session=? ORDER BY id DESC LIMIT ?", (session, limit)).fetchall()
        return ([{"id": mid, "role": role, "content": content} for mid, role, content in reversed(rows)]
                if include_ids else
                [{"role": role, "content": content} for _mid, role, content in reversed(rows)])

    def branch_before_turn(self, session: str, message_id: int):
        """Copy context before the selected turn; keep the original transcript intact."""
        branch_session = uuid.uuid4().hex
        with self._connect() as db:
            rows = db.execute("SELECT id, role, content FROM messages WHERE session=? ORDER BY id",
                              (session,)).fetchall()
            selected = next((i for i, row in enumerate(rows) if row[0] == message_id), None)
            if selected is None:
                raise ValueError('Message does not belong to this conversation')
            target = selected
            if rows[selected][1] == 'assistant':
                target = next((i for i in range(selected - 1, -1, -1)
                               if rows[i][1] == 'user'), None)
            if target is None or rows[target][1] != 'user':
                raise ValueError('Selected message has no user prompt to edit or regenerate')
            prompt = rows[target][2]
            now = datetime.now(timezone.utc).isoformat()
            db.executemany("INSERT INTO messages(session, role, content, created_at) VALUES (?, ?, ?, ?)",
                           [(branch_session, role, content, now)
                            for _mid, role, content in rows[:target]])
        return {'session': branch_session, 'prompt': prompt, 'copied_messages': target}

    def sessions(self):
        with self._connect() as db:
            rows = db.execute("SELECT session, MAX(created_at) FROM messages GROUP BY session ORDER BY MAX(created_at) DESC").fetchall()
        return [{"session": sid, "last_activity": date} for sid, date in rows]

    def store(self, key: str, value: str):
        updated_at = datetime.now(timezone.utc).isoformat()
        with self._connect() as db:
            db.execute("INSERT INTO memories(key, value, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at", (key, value, updated_at))
        return {"key": key, "updated_at": updated_at}

    def conversations(self, query=""):
        with self._connect() as db:
            rows = db.execute('''SELECT m.session, MAX(m.created_at),
                COALESCE(p.title,(SELECT content FROM messages f WHERE f.session=m.session AND f.role='user' ORDER BY id LIMIT 1)),
                COALESCE(p.pinned,0),p.title FROM messages m LEFT JOIN conversation_meta p ON p.session=m.session
                WHERE COALESCE(p.archived,0)=0 GROUP BY m.session ORDER BY COALESCE(p.pinned,0) DESC, MAX(m.created_at) DESC LIMIT 300''').fetchall()
        result = [{"session":sid, "last_activity":date, "title":" ".join((custom_title or title or "New conversation").split())[:64],
                   "pinned":bool(pin)} for sid,date,title,pin,custom_title in rows]
        return [row for row in result if query.casefold() in row['title'].casefold()]

    def pin(self, session, pinned):
        with self._connect() as db:
            db.execute('INSERT INTO conversation_meta(session,pinned) VALUES (?,?) ON CONFLICT(session) DO UPDATE SET pinned=excluded.pinned',
                       (session, int(pinned)))

    def search(self, query: str, limit: int = 10):
        terms = [part.strip() for part in query.split() if part.strip()]
        if not terms:
            return []
        clauses = " AND ".join(["(key LIKE ? OR value LIKE ?)"] * len(terms))
        params = [pattern for term in terms for pattern in (f"%{term}%", f"%{term}%")]
        with self._connect() as db:
            rows = db.execute(f"SELECT key, value, updated_at FROM memories WHERE {clauses} ORDER BY updated_at DESC LIMIT ?", (*params, limit)).fetchall()
        return [{"key": key, "value": value, "updated_at": updated_at} for key, value, updated_at in rows]
