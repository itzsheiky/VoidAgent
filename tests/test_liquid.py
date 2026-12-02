import sqlite3
from pathlib import Path

from voidagent.memory.store import ConversationStore
from voidagent.permissions.policy import PermissionPolicy
from voidagent.tools.registry import ToolRegistry
from voidagent.execution import execute_verified


def test_metadata_migration_and_archive_preserve_messages(tmp_path):
    path=tmp_path/'memory.sqlite3'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE conversation_meta(session TEXT PRIMARY KEY,pinned INTEGER NOT NULL DEFAULT 0)')
    store=ConversationStore(path)
    store.add('keep','user','Original conversation')
    with store._connect() as db:
        db.execute("INSERT INTO conversation_meta(session,title,archived) VALUES ('keep','Renamed',1)")
    assert store.conversations()==[]
    assert store.history('keep')[0]['content']=='Original conversation'
    with store._connect() as db:
        db.execute("UPDATE conversation_meta SET archived=0 WHERE session='keep'")
    assert store.conversations()[0]['title']=='Renamed'


def test_memory_delete_requires_approval_and_retains_recoverable_value(tmp_path):
    workspace=tmp_path/'workspace';workspace.mkdir()
    store=ConversationStore(tmp_path/'data.sqlite3')
    store.store('test preference','violet')
    tools=ToolRegistry(PermissionPolicy(workspace),store)
    blocked=execute_verified(tools,'memory_delete',{'key':'test preference'})
    assert not blocked['ok'] and store.search('preference')
    tools.approval=lambda tool,args:tool.name=='memory_delete' and args.key=='test preference'
    result=execute_verified(tools,'memory_delete',{'key':'test preference'})
    assert result['ok'] and not store.search('preference')
    with store._connect() as db:
        assert db.execute('SELECT value FROM memory_trash WHERE key=?',('test preference',)).fetchone()==('violet',)
