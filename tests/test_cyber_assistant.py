"""Comprehensive acceptance tests for VoidAgent Cyber Protection and Threat Intelligence."""
import hashlib
import sys
from pathlib import Path

import cv2
import pytest
from fastapi.testclient import TestClient

from voidagent.agent.fast import direct_action
from voidagent.protection import (
    permitted_path,
    inspect_file,
    inspect_url,
    decode_qr,
    analyze_scam_content,
    get_system_security_report,
    get_network_security_overview,
    scan_project_security,
    quarantine_file,
    restore_file,
    delete_quarantined_file,
    list_quarantined_files,
    export_security_report,
    DownloadMonitor,
)
from voidagent.security.url_scanner import inspect_url_comprehensive
from voidagent.security.qr_scanner import parse_upi, parse_wifi
from voidagent.security.analyzer import inspect_file_deep, calculate_hashes, calculate_entropy
from voidagent.api.app import create_app
from voidagent.config import Settings
from voidagent.brains.ollama import OllamaBrain
from voidagent.brains.ollama_service import ManagedOllamaService


def test_windows_paths_with_spaces_parentheses_and_unicode(tmp_path):
    """Verify robust Windows path resolution across drives, spaces, parentheses, quotes, and Unicode."""
    weird_dir = tmp_path / "Program Files (x86)" / "Cyber (Defense)" / "Üñîçødé_Tëst"
    weird_dir.mkdir(parents=True)
    sample_file = weird_dir / "app (x64) [v1.0].bin"
    sample_content = b"TEST CONTENT 1234567890"
    sample_file.write_bytes(sample_content)

    # 1. Quoted path with spaces and parentheses
    quoted_str = f'"{sample_file}"'
    resolved = permitted_path(quoted_str, allow_system=True)
    assert resolved.is_file()
    assert resolved.resolve() == sample_file.resolve()

    # 2. Single-quoted path
    single_quoted_str = f"'{sample_file}'"
    resolved2 = permitted_path(single_quoted_str, allow_system=True)
    assert resolved2 == sample_file.resolve()

    # 3. Direct inspection
    rep = inspect_file(resolved)
    assert rep['sha256'] == hashlib.sha256(sample_content).hexdigest()
    assert rep['size'] == len(sample_content)

    # Relative paths are anchored to the supplied workspace, not the process cwd.
    assert permitted_path(str(sample_file.relative_to(tmp_path)), workspace=tmp_path,
                          allow_system=True) == sample_file.resolve()

    link = tmp_path / 'linked file.bin'
    try:
        link.symlink_to(sample_file)
    except (OSError, NotImplementedError):
        pass
    else:
        with pytest.raises(ValueError, match='Symbolic links'):
            permitted_path(str(link), allow_system=True)


def test_eicar_harmless_test_file_detection(tmp_path):
    """Verify YARA detection and classification of standard EICAR harmless test string."""
    eicar_bytes = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
    eicar_file = tmp_path / "eicar.com"
    eicar_file.write_bytes(eicar_bytes)

    res = inspect_file(eicar_file)
    assert res['assessment'] == "Confirmed threat detection"
    assert any("EICAR" in finding for finding in res['findings'])
    assert res['executed'] is False
    assert res['uploaded'] is False


def test_benign_executable_and_entropy_analysis():
    """Verify PE analysis, Authenticode digital signature, and entropy on real Python binary."""
    python_exe = Path(sys.executable)
    if not python_exe.is_file():
        pytest.skip("Python executable not found")

    rep = inspect_file(python_exe)
    assert rep['true_type'] == 'Windows executable'
    assert rep['extension'] == '.exe'
    assert 4.0 <= rep['entropy'] <= 7.8
    assert rep['pe_analysis']['available'] is True
    assert rep['pe_analysis']['section_count'] > 0
    assert 'machine' in rep['pe_analysis']
    assert rep['signature']['status'] in {'Valid', 'Signed', 'NotSigned', 'HashMismatch', 'NotTrusted', 'unavailable'}


def test_signature_query_does_not_accept_empty_status(monkeypatch, tmp_path):
    from voidagent.security import analyzer

    if sys.platform != 'win32':
        pytest.skip('Windows Authenticode only')
    sample = tmp_path / 'unsigned.exe'
    sample.write_bytes(b'MZ')
    monkeypatch.setattr(analyzer.shutil, 'which', lambda name: name)

    class Result:
        returncode = 0
        stderr = ''
        stdout = '{"status":"","signer":"","issuer":""}'

    monkeypatch.setattr(analyzer.subprocess, 'run', lambda *args, **kwargs: Result())
    report = analyzer.check_authenticode(sample)
    assert report['status'] == 'unavailable'
    assert 'empty' in report['reason']


def test_agent_quarantine_cannot_move_file_outside_allowed_roots(tmp_path):
    from voidagent.permissions.policy import PermissionPolicy
    from voidagent.tools.registry import ToolRegistry, ToolError

    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    outside = tmp_path / 'outside.txt'
    outside.write_text('preserve me', encoding='utf-8')
    registry = ToolRegistry(PermissionPolicy(workspace), approval=lambda *_: True)
    with pytest.raises(ToolError, match='workspace or Downloads'):
        registry.execute('protection_quarantine_file',
                         {'path': str(outside), 'reason': 'test'})
    assert outside.read_text(encoding='utf-8') == 'preserve me'


def test_extension_mismatch_and_double_extension(tmp_path):
    """Verify detection of masqueraded extensions and double extensions."""
    disguised = tmp_path / "invoice.pdf.exe"
    disguised.write_bytes(b"MZ" + b"\x00" * 100)

    res = inspect_file(disguised)
    assert any("double extension" in f.lower() for f in res['findings'])

    fake_doc = tmp_path / "photo.png"
    fake_doc.write_bytes(b"MZ" + b"\x00" * 100)
    res2 = inspect_file(fake_doc)
    assert any("does not match" in f for f in res2['findings'])


def test_phishing_and_homograph_url_detection():
    """Verify detection of typosquatting, homographs, punycode, and misleading subdomains."""
    # Lookalike
    res1 = inspect_url_comprehensive("https://g00gle.com/login", live_network=False)
    assert any("brand" in f.lower() or "typosquatting" in f.lower() for f in res1['findings'])

    # Unicode Homograph
    res2 = inspect_url_comprehensive("https://раураl.com/account", live_network=False)
    assert any("homograph" in f.lower() for f in res2['findings'])

    # Punycode
    res3 = inspect_url_comprehensive("https://xn--e1afmkfd.xn--p1ai", live_network=False)
    assert any("punycode" in f.lower() for f in res3['findings'])

    # Misleading subdomain
    res4 = inspect_url_comprehensive("https://paypal.com.account-update.xyz/verify", live_network=False)
    assert any("misleading subdomain" in f.lower() for f in res4['findings'])

    # URL Shortener
    res5 = inspect_url_comprehensive("https://bit.ly/3xY12z", live_network=False)
    assert any("shortening service" in f.lower() for f in res5['findings'])

    # Benign URL
    res6 = inspect_url("https://example.com")
    assert "safety is unknown" in res6['assessment']


def test_qr_code_upi_and_wifi_parsing(tmp_path):
    """Verify QR code decoding and UPI scam parameter inspection."""
    # Test UPI parsing directly
    upi_str = "upi://pay?pa=support.refund@okaxis&pn=Customer+Support+Refund&am=45000&cu=INR&tn=Refund"
    upi_parsed = parse_upi(upi_str)
    assert upi_parsed['is_upi'] is True
    assert upi_parsed['amount'] == '45000'
    assert any("PIN sends money" in f for f in upi_parsed['findings'])
    assert any("scam risk" in f.lower() for f in upi_parsed['findings'])

    # Test Wi-Fi parsing directly
    wifi_str = "WIFI:S:MyOffice;T:WPA;P:SuperSecretPass;H:false;;"
    wifi_parsed = parse_wifi(wifi_str)
    assert wifi_parsed['is_wifi'] is True
    assert wifi_parsed['ssid'] == 'MyOffice'

    # Test full QR image encoding and decoding
    encoder = cv2.QRCodeEncoder_create()
    qr_img = tmp_path / "upi_qr.png"
    assert cv2.imwrite(str(qr_img), encoder.encode(upi_str))

    decoded = decode_qr(qr_img)
    assert decoded['decoded'] is True
    assert decoded['primary_kind'] == 'UPI Payment Request'
    assert any("PIN sends money" in f for f in decoded['findings'])


def test_scam_message_and_urgency_analyzer():
    """Verify social engineering, fake bank KYC urgency, and job scam analysis."""
    msg = (
        "URGENT NOTICE: Your State Bank account will be suspended within 24 hours due to expired KYC verification. "
        "Click immediately to update your PAN and avoid legal action."
    )
    rep = analyze_scam_content(msg)
    assert rep['risk_score'] >= 50
    assert rep['urgency_score'] > 0
    assert any("KYC" in cat['category'] for cat in rep['flagged_categories'])
    assert len(rep['precautions']) > 0

    job_msg = "Earn $500/day working from home doing telegram interview. Pay registration fee to HR manager."
    rep2 = analyze_scam_content(job_msg)
    assert any("Job" in cat['category'] for cat in rep2['flagged_categories'])


def test_read_only_system_health_audit():
    """Verify system security health audit executes without modifying system settings."""
    report = get_system_security_report()
    assert report['read_only'] is True
    assert 0 <= report['health_score'] <= 100
    assert report['status'] in {'Healthy', 'Warning', 'High Risk'}
    assert 'defender' in report
    assert 'firewall' in report
    assert 'uac_and_registry' in report


def test_defensive_network_monitor():
    """Verify defensive network inspection reads active connections and listening ports."""
    overview = get_network_security_overview()
    assert overview['defensive_mode'] is True
    assert isinstance(overview['active_connections'], list)
    assert isinstance(overview['listening_ports'], list)
    assert isinstance(overview['adapters'], list)


def test_developer_security_and_secret_redaction(tmp_path):
    """Verify secret detection with masking and static vulnerability patterns."""
    code_file = tmp_path / "vulnerable_app.py"
    fake_aws_key = "AKIA" + "1234567890ABCDEF"
    fake_github_token = "ghp_" + "A" * 36
    code_content = """
import os
import subprocess

# Sensitive AWS credentials
AWS_KEY = "__AWS_KEY__"
GITHUB_TOKEN = "__GITHUB_TOKEN__"

def run_command(user_input):
    # Command Injection Risk
    subprocess.Popen("echo " + user_input, shell=True)

def query_user(user_id):
    # SQL Injection Risk
    cursor.execute(f"SELECT * FROM users WHERE id = {user_id}")
"""
    code_content = code_content.replace("__AWS_KEY__", fake_aws_key).replace("__GITHUB_TOKEN__", fake_github_token)
    code_file.write_text(code_content, encoding='utf-8')

    rep = scan_project_security(tmp_path)
    assert rep['scanned_files_count'] >= 1
    assert rep['findings_total'] >= 3

    # Ensure discovered secrets are redacted
    for f in rep['findings']:
        if f['rule_id'] == 'AWS-ACCESS-KEY':
            assert fake_aws_key not in f['evidence']
            assert "AKIA" in f['evidence'] and "****" in f['evidence']
        if f['rule_id'] == 'GITHUB-TOKEN':
            assert fake_github_token not in f['evidence']
            assert "ghp_" in f['evidence'] and "****" in f['evidence']


def test_quarantine_isolation_restoration_and_deletion(tmp_path):
    """Verify safe reversible quarantine, scrambling, restoration, and deletion."""
    test_file = tmp_path / "suspicious_payload.bin"
    original_data = b"POTENTIALLY_DANGEROUS_PAYLOAD_DATA_12345"
    test_file.write_bytes(original_data)
    orig_hash = hashlib.sha256(original_data).hexdigest()

    # 1. Quarantine
    q_res = quarantine_file(test_file, "Test heuristic alert", ["EICAR signature"])
    assert not test_file.exists()  # Removed from original location
    item_id = q_res['id']
    assert q_res['sha256'] == orig_hash

    # Listed in quarantine
    q_list = list_quarantined_files()
    assert any(item['id'] == item_id for item in q_list)

    # 2. Restore
    test_file.write_bytes(b'NEWER USER FILE')
    with pytest.raises(FileExistsError, match='already exists'):
        restore_file(item_id)
    assert test_file.read_bytes() == b'NEWER USER FILE'
    test_file.unlink()
    r_res = restore_file(item_id)
    assert test_file.exists()
    assert test_file.read_bytes() == original_data
    assert hashlib.sha256(test_file.read_bytes()).hexdigest() == orig_hash

    # 3. Quarantine again and permanently delete
    q_res2 = quarantine_file(test_file, "Test permanent erase", ["Malware sample"])
    del_res = delete_quarantined_file(q_res2['id'])
    assert del_res['deleted'] is True
    assert not any(item['id'] == q_res2['id'] for item in list_quarantined_files())


def test_voice_and_natural_language_security_shortcuts():
    """Verify natural-language commands route directly to security tools."""
    assert direct_action("Scan file D:\\sample.exe for malware") == (
        "protection_inspect_file", {"path": "D:\\sample.exe"}
    )
    assert direct_action("Check link https://bank-secure.xyz") == (
        "protection_check_url", {"url": "https://bank-secure.xyz"}
    )
    assert direct_action("Check my firewall") == ("protection_system_health", {})
    assert direct_action("Show suspicious network connections") == ("protection_network_status", {})
    assert direct_action("Generate a security report") == (
        "protection_security_report", {"format": "markdown"}
    )


def test_security_rest_api_endpoints(tmp_path, monkeypatch):
    """Verify FastAPI security endpoints respond correctly with real analysis."""
    (tmp_path / 'frontend/assets').mkdir(parents=True)
    settings = Settings.load()
    from dataclasses import replace
    test_settings = replace(
        settings,
        home=tmp_path,
        workspace=tmp_path / 'workspace',
        database=tmp_path / 'data' / 'test.sqlite3'
    )
    test_settings.workspace.mkdir(parents=True, exist_ok=True)

    async def offline(_brain):
        return {'online': False, 'installed': False, 'model': test_settings.model, 'models': []}
    monkeypatch.setattr(OllamaBrain, 'status', offline)
    monkeypatch.setattr(ManagedOllamaService, 'ensure_running', lambda _service: {'online': True})

    with TestClient(create_app(test_settings)) as client:
        # System Health
        res = client.get('/api/security/system_health')
        assert res.status_code == 200
        assert res.json()['read_only'] is True

        # URL Scan
        res_url = client.post('/api/security/scan/url', json={'url': 'https://example.com'})
        assert res_url.status_code == 200
        assert 'example.com' in res_url.json()['host']

        outside = tmp_path / 'outside-workspace.txt'
        outside.write_text('User data', encoding='utf-8')
        blocked = client.post('/api/security/quarantine/isolate', json={'path': str(outside)})
        assert blocked.status_code == 400
        assert outside.read_text(encoding='utf-8') == 'User data'

        # Scam Scan
        res_scam = client.post('/api/security/scan/scam', json={'text': 'Urgent KYC update required within 24 hours'})
        assert res_scam.status_code == 200
        assert 'risk_score' in res_scam.json()

        # Security Report
        res_rep = client.get('/api/security/report?format=markdown')
        assert res_rep.status_code == 200
        assert '# VoidAgent' in res_rep.json()['report']
