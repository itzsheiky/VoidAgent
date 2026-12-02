"""Threat Intelligence Hub: OSV, URLhaus, VirusTotal, AbuseIPDB, and key management."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

CONFIG_PATH = Path(__file__).resolve().parents[2] / 'data' / 'security_config.json'


def load_security_config() -> dict[str, Any]:
    """Load threat intelligence configuration and API keys securely."""
    if not CONFIG_PATH.is_file():
        return {
            'virustotal_key': '',
            'abuseipdb_key': '',
            'safebrowsing_key': '',
            'monitored_folders': [str(Path.home() / 'Downloads')],
            'file_exclusions': ['.tmp', '.crdownload', '.part'],
        }
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding='utf-8'))
        return data
    except Exception:
        return {}


def save_security_config(config: dict[str, Any]) -> dict[str, Any]:
    """Save threat intelligence configuration securely."""
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    current = load_security_config()
    current.update(config)
    CONFIG_PATH.write_text(json.dumps(current, indent=2), encoding='utf-8')
    return get_public_config_status()


def get_public_config_status() -> dict[str, Any]:
    """Return status of configured threat intel services without leaking private keys."""
    cfg = load_security_config()
    return {
        'virustotal_configured': bool(cfg.get('virustotal_key')),
        'abuseipdb_configured': bool(cfg.get('abuseipdb_key')),
        'safebrowsing_configured': bool(cfg.get('safebrowsing_key')),
        'osv_available': True,       # Always available without key
        'urlhaus_available': True,   # Always available without key
        'monitored_folders': cfg.get('monitored_folders', [str(Path.home() / 'Downloads')]),
        'file_exclusions': cfg.get('file_exclusions', [])
    }


def query_osv_package(package_name: str, version: str, ecosystem: str = "PyPI") -> dict[str, Any]:
    """Query Google's OSV open-source vulnerability database (no key required)."""
    url = "https://api.osv.dev/v1/query"
    payload = {
        "package": {"name": package_name, "ecosystem": ecosystem},
        "version": version
    }
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.post(url, json=payload)
            if resp.status_code == 200:
                vulns = resp.json().get('vulns', [])
                records = []
                for v in vulns:
                    records.append({
                        'id': v.get('id'),
                        'summary': v.get('summary', 'No summary provided'),
                        'details': v.get('details', '')[:300],
                        'references': [r.get('url') for r in v.get('references', [])][:3]
                    })
                return {
                    'checked': True,
                    'package': package_name,
                    'version': version,
                    'vulnerability_count': len(records),
                    'vulnerabilities': records
                }
    except Exception as exc:
        return {'checked': False, 'package': package_name, 'error': str(exc)}
    return {'checked': True, 'package': package_name, 'version': version, 'vulnerability_count': 0, 'vulnerabilities': []}


def query_virustotal_hash(file_hash: str) -> dict[str, Any]:
    """Query VirusTotal v3 for a file hash if an API key is configured."""
    cfg = load_security_config()
    api_key = cfg.get('virustotal_key')
    if not api_key:
        return {'status': 'unavailable', 'reason': 'VirusTotal API key is not configured in Settings'}

    url = f"https://www.virustotal.com/api/v3/files/{file_hash}"
    headers = {"x-apikey": api_key}

    try:
        with httpx.Client(timeout=6.0) as client:
            resp = client.get(url, headers=headers)
            if resp.status_code == 200:
                attr = resp.json().get('data', {}).get('attributes', {})
                stats = attr.get('last_analysis_stats', {})
                malicious = stats.get('malicious', 0)
                suspicious = stats.get('suspicious', 0)
                harmless = stats.get('harmless', 0)
                undetected = stats.get('undetected', 0)
                total = malicious + suspicious + harmless + undetected

                return {
                    'status': 'completed',
                    'malicious_count': malicious,
                    'suspicious_count': suspicious,
                    'total_scanners': total,
                    'verdict': f"{malicious}/{total} security vendors flagged this hash as malicious",
                    'threat_name': attr.get('popular_threat_classification', {}).get('suggested_threat_label')
                }
            elif resp.status_code == 404:
                return {'status': 'not_found', 'verdict': 'Hash not found in VirusTotal database (unseen sample)'}
            elif resp.status_code == 401:
                return {'status': 'error', 'reason': 'Invalid VirusTotal API key'}
            elif resp.status_code == 429:
                return {'status': 'rate_limited', 'reason': 'VirusTotal API rate limit exceeded'}
    except Exception as exc:
        return {'status': 'error', 'reason': str(exc)}

    return {'status': 'error', 'reason': f"HTTP status {resp.status_code}"}


def query_abuseipdb(ip_address: str) -> dict[str, Any]:
    """Query AbuseIPDB for IP reputation if an API key is configured."""
    cfg = load_security_config()
    api_key = cfg.get('abuseipdb_key')
    if not api_key:
        return {'status': 'unavailable', 'reason': 'AbuseIPDB API key is not configured'}

    url = 'https://api.abuseipdb.com/api/v2/check'
    params = {'ipAddress': ip_address, 'maxAgeInDays': '90'}
    headers = {'Key': api_key, 'Accept': 'application/json'}

    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.get(url, headers=headers, params=params)
            if resp.status_code == 200:
                data = resp.json().get('data', {})
                score = data.get('abuseConfidenceScore', 0)
                total_reports = data.get('totalReports', 0)
                return {
                    'status': 'completed',
                    'ip': ip_address,
                    'abuse_confidence_score': score,
                    'total_reports': total_reports,
                    'isp': data.get('isp'),
                    'country': data.get('countryCode'),
                    'verdict': f"Abuse confidence score: {score}% with {total_reports} reports"
                }
    except Exception as exc:
        return {'status': 'error', 'reason': str(exc)}

    return {'status': 'error', 'reason': f"HTTP status {resp.status_code}"}
