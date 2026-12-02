import hashlib
import time

import cv2
import pytest
from dataclasses import replace
from fastapi.testclient import TestClient

from voidagent.agent.fast import direct_action
from voidagent.coding import diff_latest, rollback
from voidagent.permissions.policy import PermissionPolicy
from voidagent.protection import DownloadMonitor, decode_qr, inspect_file, inspect_url, permitted_path
from voidagent.tools.productivity import run_code
from voidagent.tools.registry import ToolRegistry
from voidagent.api.app import create_app
from voidagent.config import Settings
from voidagent.brains.ollama import OllamaBrain
from voidagent.brains.ollama_service import ManagedOllamaService


def test_voice_routes_are_bounded():
    assert direct_action('Open the first video for Python basics') == ('browser_first_video', {'query': 'python basics'})
    assert direct_action('Pause video') == ('music_control', {'action': 'pause'})
    assert direct_action('Check link https://example.com') == ('protection_check_url', {'url': 'https://example.com'})
    assert direct_action('Scan file C:\\Users\\test\\Downloads\\sample.exe') == (
        'protection_inspect_file', {'path': 'C:\\Users\\test\\Downloads\\sample.exe'})


def test_direct_spoken_text_tool_works_with_model_offline(tmp_path, monkeypatch):
    (tmp_path / 'frontend/assets').mkdir(parents=True)
    settings = replace(Settings.load(), home=tmp_path, workspace=tmp_path / 'workspace',
                       database=tmp_path / 'data' / 'test.sqlite3')
    async def offline(_brain):
        return {'online': False, 'installed': False, 'model': settings.model, 'models': []}
    monkeypatch.setattr(OllamaBrain, 'status', offline)
    monkeypatch.setattr(ManagedOllamaService, 'ensure_running', lambda _service: {'online': True})
    with TestClient(create_app(settings)) as client:
        response = client.post('/api/chat', json={'prompt': 'Check link http://example.com/login',
                                                   'session': 'spoken-fixture', 'mode': 'Auto'})
    assert response.status_code == 200
    assert 'protection_check_url' in response.text
    assert 'Verified success' in response.text


def test_read_only_file_and_qr_inspection(tmp_path):
    workspace, downloads = tmp_path / 'workspace', tmp_path / 'Downloads'
    workspace.mkdir(); downloads.mkdir()
    disguised = downloads / 'photo.jpg'
    disguised.write_bytes(b'MZ' + b'X' * 40)
    result = inspect_file(permitted_path(str(disguised), workspace, downloads))
    assert result['sha256'] == hashlib.sha256(disguised.read_bytes()).hexdigest()
    assert result['true_type'] == 'Windows executable'
    assert any('does not match' in finding for finding in result['findings'])
    assert result['executed'] is False and result['uploaded'] is False
    assert disguised.exists()
    outside = tmp_path / 'outside.exe'; outside.write_bytes(b'MZ')
    with pytest.raises(ValueError):
        permitted_path(str(outside), workspace, downloads)
    encoder = cv2.QRCodeEncoder_create()
    qr = workspace / 'link.png'
    assert cv2.imwrite(str(qr), encoder.encode('http://example.com/login'))
    decoded = decode_qr(qr)
    assert decoded['decoded'] and decoded['opened'] is False
    assert decoded['links'][0]['findings'] == ['Uses unencrypted HTTP']
    assert 'safety is unknown' in inspect_url('https://example.com')['assessment']


def test_revision_diff_and_rollback_preserve_newer_work(tmp_path):
    workspace = tmp_path / 'workspace'; workspace.mkdir()
    policy = PermissionPolicy(workspace)
    registry = ToolRegistry(policy, approval=lambda _tool, _arguments: True)
    source = workspace / 'main.py'; source.write_text('print(1)\n', encoding='utf-8')
    result = registry.execute('files_write', {'path': 'main.py', 'content': 'print(2)\n'})
    assert result['revision']
    diff = diff_latest(policy, 'main.py')
    assert '-print(1)' in diff['diff'] and '+print(2)' in diff['diff']
    restored = rollback(policy, 'main.py', result['revision'])
    assert restored['restored_sha256'] and source.read_text() == 'print(1)\n'
    with pytest.raises(ValueError):
        rollback(policy, 'main.py', result['revision'])
    build = run_code(policy, 'main.py', 'python')
    assert build['return_code'] == 0 and build['commands'][0]['stdout'].strip() == '1'


@pytest.mark.skipif(__import__('os').name != 'nt', reason='Windows directory events')
def test_download_event_waits_for_completed_file(tmp_path):
    workspace, downloads = tmp_path / 'workspace', tmp_path / 'Downloads'
    workspace.mkdir(); downloads.mkdir()
    monitor = DownloadMonitor(downloads, workspace)
    monitor.start()
    try:
        partial = downloads / 'invoice.pdf.crdownload'
        partial.write_bytes(b'MZ' + b'X' * 30)
        time.sleep(.3)
        assert monitor.status()['alerts'] == []
        target = downloads / 'invoice.pdf.exe'
        partial.rename(target)
        deadline = time.monotonic() + 8
        while not monitor.status()['alerts'] and time.monotonic() < deadline:
            time.sleep(.2)
        assert monitor.status()['alerts'][0]['name'] == target.name
    finally:
        monitor.stop()
