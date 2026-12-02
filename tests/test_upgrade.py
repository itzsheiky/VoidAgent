from pathlib import Path
import zipfile
import threading

import pytest

from voidagent.tools.productivity import extract_zip
from voidagent.permissions.policy import PermissionPolicy
from voidagent.tools.registry import ToolRegistry
from voidagent.execution import execute_verified
from voidagent.agent.fast import direct_action


def test_zip_blocks_traversal(tmp_path):
    with zipfile.ZipFile(tmp_path/'bad.zip', 'w') as z:
        z.writestr('../escape.txt', 'bad')
    with pytest.raises(ValueError):
        extract_zip(PermissionPolicy(tmp_path), 'bad.zip', 'unpacked')
    assert not (tmp_path.parent/'escape.txt').exists()


def test_failure_envelope_cannot_claim_success(tmp_path):
    (tmp_path/'workspace').mkdir()
    registry = ToolRegistry(PermissionPolicy(tmp_path/'workspace'))
    result = execute_verified(registry, 'files_read', {'path':'absent.txt'})
    assert not result['ok'] and result['status'] == 'Failed'
    assert result['verification']['verified'] is False
    assert {'tool','result','error','duration_ms','evidence','status'} <= result.keys()


def test_direct_routes_are_specific():
    assert direct_action('Open Calculator') == ('apps_launch', {'name':'calculator'})
    assert direct_action('Calculate 17 * 23')[0] == 'calculator_evaluate'
    assert direct_action('Open Calculator and delete my files') is None


def test_tool_execution_approval_denied(tmp_path):
    registry = ToolRegistry(PermissionPolicy(tmp_path/'workspace'))
    result = execute_verified(registry, 'terminal_execute', {'command':'Write-Output 42'})
    assert result['status'] == 'Blocked' and not result['ok']
