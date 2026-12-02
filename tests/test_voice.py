from dataclasses import replace

from fastapi.testclient import TestClient

from voidagent.agent.fast import direct_action
from voidagent.api.app import create_app
from voidagent.config import Settings
from voidagent.voice import voice


def test_spoken_app_commands_use_verified_launcher():
    assert direct_action('Open Notepad and verify its window') == (
        'apps_launch', {'name': 'notepad'}
    )
    assert direct_action('Open Genshin Impact') == (
        'apps_launch', {'name': 'genshin impact'}
    )
    assert direct_action('Open this webpage') is None


def test_voice_endpoints_preserve_recognition_and_validate_stop(tmp_path, monkeypatch):
    settings = replace(Settings.load(), database=tmp_path / 'history.sqlite3',
                       workspace=tmp_path / 'workspace')
    monkeypatch.setattr(voice, 'listen', lambda: {
        'status': 'recognized', 'text': 'Open Notepad', 'confidence': 0.91,
    })
    monkeypatch.setattr(voice, 'stop', lambda kind=None: kind == 'listen')
    client = TestClient(create_app(settings))
    assert client.get('/api/voice/status').json()['available']
    assert client.post('/api/voice/listen').json() == {
        'status': 'recognized', 'text': 'Open Notepad', 'confidence': 0.91,
    }
    assert client.post('/api/voice/stop', json={'kind': 'listen'}).json() == {'stopped': True}
    assert client.post('/api/voice/stop', json={'kind': 'invalid'}).status_code == 400
