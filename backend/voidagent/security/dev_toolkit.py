"""Developer Security Toolkit: static code analysis, secret detection, Bandit, and dependency auditing."""
from __future__ import annotations

import json
import os
import re
import subprocess
import zipfile
from pathlib import Path
from typing import Any

# Secret Detection Regex Patterns (Gitleaks-style)
SECRET_PATTERNS = [
    {
        'id': 'AWS-ACCESS-KEY',
        'name': 'AWS Access Key ID',
        'regex': r'\b(AKIA[0-9A-Z]{16})\b',
        'severity': 'Critical',
        'fix': 'Revoke the AWS access key immediately and store credentials in AWS IAM Secrets Manager or environment variables.'
    },
    {
        'id': 'GITHUB-TOKEN',
        'name': 'GitHub Personal Access Token',
        'regex': r'\b(ghp_[a-zA-Z0-9]{36}|github_pat_[a-zA-Z0-9_]{82})\b',
        'severity': 'Critical',
        'fix': 'Revoke the compromised GitHub token and use GitHub Actions secrets or environment variables.'
    },
    {
        'id': 'SLACK-TOKEN',
        'name': 'Slack Bot / App Token',
        'regex': r'\b(xox[baprs]-[0-9a-zA-Z]{10,48})\b',
        'severity': 'High',
        'fix': 'Rotate the Slack token and store via secure secret management.'
    },
    {
        'id': 'PRIVATE-KEY',
        'name': 'Private Cryptographic Key',
        'regex': r'-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----',
        'severity': 'Critical',
        'fix': 'Remove private key file from source code and replace with secure key vault or KMS.'
    },
    {
        'id': 'GENERIC-API-KEY',
        'name': 'Hardcoded API Key / Secret Token',
        'regex': r'''(?i)\b(?:api_key|apikey|secret_key|client_secret|auth_token)\s*[:=]\s*["']([a-zA-Z0-9_\-]{16,64})["']''',
        'severity': 'High',
        'fix': 'Move hardcoded credentials to a .env file excluded by .gitignore or an environment secret vault.'
    },
    {
        'id': 'DB-CONN-STRING',
        'name': 'Database URI with Password',
        'regex': r'''\b(?:postgres|mysql|mongodb(?:\+srv)?):\/\/[^:\s]+:([^@\s]{3,})@[a-zA-Z0-9_\-\.]+''',
        'severity': 'High',
        'fix': 'Extract database password into environment variables.'
    },
    {
        'id': 'JWT-TOKEN',
        'name': 'JSON Web Token (JWT)',
        'regex': r'\beyJ[a-zA-Z0-9_\-]{10,}\.eyJ[a-zA-Z0-9_\-]{10,}\.[a-zA-Z0-9_\-]{10,}\b',
        'severity': 'Medium',
        'fix': 'Never commit authentication JWT tokens directly to repository code.'
    }
]

# Vulnerability Patterns across Codebases
CODE_VULN_PATTERNS = [
    {
        'id': 'SQL-INJECTION',
        'name': 'Potential SQL Injection',
        'regex': r'''(?i)(?:execute|query|cursor\.execute)\s*\(\s*(?:f["'].*SELECT.*\{|["'].*SELECT.*["']\s*%)''',
        'severity': 'Critical',
        'fix': 'Use parameterized queries or ORM query builders instead of raw string formatting.'
    },
    {
        'id': 'COMMAND-INJECTION',
        'name': 'Unsafe Command Execution',
        'regex': r'''(?i)(?:os\.system|subprocess\.Popen|subprocess\.run|child_process\.exec)\s*\([^)]*shell\s*=\s*True''',
        'severity': 'High',
        'fix': 'Avoid shell=True. Pass command arguments as a list to prevent arbitrary shell interpretation.'
    },
    {
        'id': 'UNSAFE-DESERIALIZATION',
        'name': 'Insecure Object Deserialization',
        'regex': r'''\b(?:pickle\.loads|yaml\.load\([^)]*Loader\s*=\s*(?:yaml\.)?Loader)\b''',
        'severity': 'High',
        'fix': 'Avoid pickle for untrusted input. Use yaml.safe_load() or JSON for serialized data.'
    },
    {
        'id': 'XSS-DOM',
        'name': 'Cross-Site Scripting (DOM XSS)',
        'regex': r'''\b(?:innerHTML|outerHTML|document\.write)\s*=\s*''',
        'severity': 'Medium',
        'fix': 'Use textContent, innerText, or safe templating frameworks to prevent DOM-based XSS.'
    },
    {
        'id': 'HARDCODED-IP',
        'name': 'Hardcoded Public IP Address',
        'regex': r'''\b(?:(?:1[0-9]{2}|2[0-4][0-9]|25[0-5]|[1-9][0-9]|[1-9])\.(?:[0-9]{1,3}\.){2}(?:[0-9]{1,3}))\b''',
        'severity': 'Low',
        'fix': 'Verify whether public IP is intentional or should use configuration/domain names.'
    }
]


def redact_secret(value: str) -> str:
    """Mask secret token to prevent exposing sensitive credentials in reports."""
    if len(value) <= 6:
        return '●' * len(value)
    return value[:4] + ('*' * (len(value) - 8)) + value[-4:]


def scan_file_for_secrets_and_vulns(path: Path) -> list[dict[str, Any]]:
    """Scan an individual source code file for secrets and common security patterns."""
    findings = []
    try:
        text = path.read_text(encoding='utf-8', errors='ignore')
    except Exception:
        return []

    lines = text.splitlines()

    # Secret checks
    for pat in SECRET_PATTERNS:
        for idx, line in enumerate(lines, 1):
            for match in re.finditer(pat['regex'], line):
                matched_str = match.group(0)
                findings.append({
                    'file': str(path),
                    'filename': path.name,
                    'line': idx,
                    'rule_id': pat['id'],
                    'name': pat['name'],
                    'severity': pat['severity'],
                    'evidence': line.strip()[:140].replace(matched_str, redact_secret(matched_str)),
                    'remediation': pat['fix']
                })

    # Code vulnerability checks
    for pat in CODE_VULN_PATTERNS:
        for idx, line in enumerate(lines, 1):
            if re.search(pat['regex'], line):
                findings.append({
                    'file': str(path),
                    'filename': path.name,
                    'line': idx,
                    'rule_id': pat['id'],
                    'name': pat['name'],
                    'severity': pat['severity'],
                    'evidence': line.strip()[:140],
                    'remediation': pat['fix']
                })

    return findings


def run_bandit_scan(target_path: Path) -> dict[str, Any]:
    """Execute Bandit Python security analyzer locally."""
    try:
        cmd = ['bandit', '-r', str(target_path), '-f', 'json']
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=60,
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if res.stdout.strip():
            data = json.loads(res.stdout)
            results = []
            for item in data.get('results', []):
                results.append({
                    'file': item.get('filename'),
                    'line': item.get('line_number'),
                    'test_id': item.get('test_id'),
                    'name': item.get('test_name'),
                    'severity': item.get('issue_severity', 'MEDIUM').capitalize(),
                    'confidence': item.get('issue_confidence', 'MEDIUM').capitalize(),
                    'evidence': item.get('code', '').strip()[:160],
                    'remediation': item.get('more_info', 'Follow secure coding practices')
                })
            return {
                'available': True,
                'metrics': data.get('metrics', {}),
                'findings_count': len(results),
                'findings': results
            }
    except Exception as exc:
        return {'available': False, 'error': str(exc)}
    return {'available': False, 'findings': []}


def run_pip_audit_scan(req_file: Path) -> dict[str, Any]:
    """Execute pip-audit against a requirements or pyproject file."""
    try:
        cmd = ['pip-audit', '-r', str(req_file), '-f', 'json']
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=60,
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if res.stdout.strip():
            try:
                data = json.loads(res.stdout)
                dependencies = data.get('dependencies', [])
                vulns = []
                for dep in dependencies:
                    name = dep.get('name')
                    ver = dep.get('version')
                    for v in dep.get('vulns', []):
                        vulns.append({
                            'package': name,
                            'installed_version': ver,
                            'id': v.get('id'),
                            'description': v.get('description', '')[:200],
                            'fix_versions': v.get('fix_versions', [])
                        })
                return {'available': True, 'vulnerabilities': vulns}
            except json.JSONDecodeError:
                pass
    except Exception as exc:
        return {'available': False, 'error': str(exc)}
    return {'available': False, 'vulnerabilities': []}


def scan_project_security(target: Path) -> dict[str, Any]:
    """Audit source files, project folders, or ZIP archives for vulnerabilities and secrets."""
    target = target.resolve()
    if not target.exists():
        raise ValueError(f"Path does not exist: {target}")

    findings = []
    scanned_files = 0
    extensions_to_scan = {'.py', '.js', '.ts', '.html', '.css', '.json', '.yml', '.yaml',
                          '.env', '.sh', '.ps1', '.bat', '.sql', '.php', '.java', '.go', '.rs', '.c', '.cpp'}

    # If single file
    if target.is_file():
        if target.suffix.lower() == '.zip':
            # Temporary inspection of zip
            temp_extract = target.parent / f"_scan_{target.stem}"
            temp_extract.mkdir(exist_ok=True)
            try:
                with zipfile.ZipFile(target, 'r') as zf:
                    # Safe extraction (no zip slip)
                    for member in zf.infolist():
                        if '..' not in member.filename and not member.filename.startswith(('/', '\\')):
                            zf.extract(member, temp_extract)
                res = scan_project_security(temp_extract)
                import shutil
                shutil.rmtree(temp_extract, ignore_errors=True)
                return res
            except Exception as exc:
                import shutil
                shutil.rmtree(temp_extract, ignore_errors=True)
                raise ValueError(f"Archive scan failed: {exc}")
        else:
            findings.extend(scan_file_for_secrets_and_vulns(target))
            scanned_files = 1
    else:
        # Recursive scan of directory
        for root, dirs, files in os.walk(target):
            # Skip virtual environments and git
            dirs[:] = [d for d in dirs if d not in {'.git', '.venv', 'venv', 'node_modules', '__pycache__', 'dist', 'build'}]
            for fname in files:
                p = Path(root) / fname
                if p.suffix.lower() in extensions_to_scan or fname.startswith('.env'):
                    if p.stat().st_size <= 2_000_000:  # 2MB per file limit
                        findings.extend(scan_file_for_secrets_and_vulns(p))
                        scanned_files += 1

    # Bandit scan on Python code
    bandit_report = run_bandit_scan(target)

    # Check for requirements.txt or dependencies
    pip_audit_report = {'available': False}
    if target.is_dir():
        req_path = target / 'requirements.txt'
        if req_path.is_file():
            pip_audit_report = run_pip_audit_scan(req_path)

    # Calculate summary
    critical_count = sum(1 for f in findings if f.get('severity') == 'Critical')
    high_count = sum(1 for f in findings if f.get('severity') == 'High')
    medium_count = sum(1 for f in findings if f.get('severity') == 'Medium')

    return {
        'target': str(target),
        'scanned_files_count': scanned_files,
        'findings_total': len(findings),
        'critical_count': critical_count,
        'high_count': high_count,
        'medium_count': medium_count,
        'findings': findings[:100],
        'bandit_scan': bandit_report,
        'pip_audit_scan': pip_audit_report,
        'secrets_redacted': True,
        'privacy_guarantee': '100% Local Analysis. No source code was transmitted over the network.'
    }
