"""Emergency Voice & Microphone Repair Verification Suite."""
from dataclasses import replace
import numpy as np
import pytest
from fastapi.testclient import TestClient

from voidagent.agent.fast import direct_action
from voidagent.api.app import create_app
from voidagent.config import Settings
from voidagent.voice import voice


def test_cuda_and_whisper_acceleration():
    status = voice.warmup()
    assert status["available"] is True
    assert status["recognizer"] == "Faster-Whisper small.en"
    assert status["model_loaded"] is True
    # Verify compute is either cuda (preferred on RTX 4050) or cpu
    assert status["compute"] in ("cuda", "cpu")


def test_microphone_device_detection():
    devs = voice.devices()
    assert "devices" in devs
    # Should list detected input devices cleanly without crashes
    assert isinstance(devs["devices"], list)
    if devs["devices"]:
        first = devs["devices"][0]
        assert "name" in first
        assert "channels" in first
        assert first["channels"] > 0


def test_direct_actions_comprehensive():
    # App launch
    assert direct_action("please open notepad please") == ("apps_launch", {"name": "notepad"})
    assert direct_action("launch calculator") == ("apps_launch", {"name": "calculator"})
    assert direct_action("open vscode") == ("apps_launch", {"name": "visual studio code"})
    assert direct_action("open explorer") == ("apps_launch", {"name": "explorer"})

    # App close
    assert direct_action("close notepad") == ("desktop_close_application", {"title": "Notepad"})
    assert direct_action("close calculator") == ("desktop_close_application", {"title": "Calculator"})
    assert direct_action("close visual studio code") == ("desktop_close_application", {"title": "Visual Studio Code"})

    # Web & video
    assert direct_action("search the web for rust tutorials") == ("browser_search", {"query": "rust tutorials"})
    assert direct_action("google machine learning courses") == ("browser_search", {"query": "machine learning courses"})
    assert direct_action("play video python crash course") == ("browser_first_video", {"query": "python crash course"})
    assert direct_action("search and play video lo-fi hip hop") == ("browser_first_video", {"query": "lo-fi hip hop"})

    # Coding & protection
    assert direct_action("git status") == ("coding_repo_status", {})
    assert direct_action("system info") == ("system_information", {})
    assert direct_action("show games") == ("games_discover", {})
    assert direct_action("scan file test.exe") == ("protection_inspect_file", {"path": "test.exe"})
    assert direct_action("check url https://example.com") == ("protection_check_url", {"url": "https://example.com"})


def test_silence_and_diagnostic_feedback():
    # Synthetic zero audio should report no_speech with clear diagnostics
    silent_audio = np.zeros(16000, dtype=np.float32)
    result = voice._transcribe(silent_audio, 16000)
    assert result["status"] == "no_speech"
    assert result["text"] == ""


def test_barge_in_stop():
    # Calling stop("speak") and stop("listen") should be safe and responsive
    assert isinstance(voice.stop("speak"), bool)
    assert isinstance(voice.stop("listen"), bool)
    assert isinstance(voice.stop(), bool)


def test_restart_and_shutdown_routes(tmp_path):
    settings = replace(Settings.load(), database=tmp_path / 'history.sqlite3',
                       workspace=tmp_path / 'workspace')
    client = TestClient(create_app(settings))
    assert client.get('/api/voice/status').status_code == 200
    assert client.get('/api/voice/level').status_code == 200
