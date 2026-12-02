"""Read-only Windows security health audit dashboard."""
from __future__ import annotations

import json
import os
import subprocess
import winreg
from pathlib import Path
from typing import Any

import psutil


def run_powershell_json(script: str, timeout: int = 8) -> Any:
    """Run read-only PowerShell command and parse JSON output."""
    if os.name != 'nt':
        return None
    try:
        res = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script],
                             capture_output=True, text=True, timeout=timeout,
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if res.returncode == 0 and res.stdout.strip():
            return json.loads(res.stdout)
    except Exception:
        pass
    return None


def get_defender_status() -> dict[str, Any]:
    """Audit Windows Defender status (read-only)."""
    script = """
    try {
        $s = Get-MpComputerStatus -ErrorAction Stop
        @{
            available = $true
            antivirus_enabled = [bool]$s.AntivirusEnabled
            realtime_protection = [bool]$s.RealTimeProtectionEnabled
            behavior_monitor = [bool]$s.BehaviorMonitorEnabled
            ioav_protection = [bool]$s.IoavProtectionEnabled
            signature_age_days = [int]$s.AntivirusSignatureAge
            engine_version = [string]$s.AMEngineVersion
            signature_version = [string]$s.AntivirusSignatureVersion
            full_scan_age_days = [int]$s.FullScanAge
        } | ConvertTo-Json -Compress
    } catch {
        @{ available = $false; error = $_.Exception.Message } | ConvertTo-Json -Compress
    }
    """
    res = run_powershell_json(script)
    if not res:
        return {'available': False, 'status': 'Unknown', 'reason': 'Unable to query Defender status'}

    findings = []
    if not res.get('realtime_protection'):
        findings.append("CRITICAL: Windows Defender Real-Time Protection is DISABLED")
    if not res.get('antivirus_enabled'):
        findings.append("CRITICAL: Windows Defender Antivirus is reported as INACTIVE")
    if res.get('signature_age_days', 0) > 7:
        findings.append(f"Defender virus definitions are outdated ({res.get('signature_age_days')} days old)")

    return {
        'available': res.get('available', False),
        'realtime_protection': res.get('realtime_protection', False),
        'antivirus_enabled': res.get('antivirus_enabled', False),
        'signature_age_days': res.get('signature_age_days', 0),
        'signature_version': res.get('signature_version', 'Unknown'),
        'findings': findings
    }


def get_firewall_status() -> dict[str, Any]:
    """Audit Windows Firewall profiles (read-only)."""
    script = """
    try {
        $p = Get-NetFirewallProfile -ErrorAction Stop
        $res = @()
        foreach ($item in $p) {
            $res += @{
                name = $item.Name
                enabled = [bool]$item.Enabled
                default_inbound = [string]$item.DefaultInboundAction
                default_outbound = [string]$item.DefaultOutboundAction
            }
        }
        @{ available = $true; profiles = $res } | ConvertTo-Json -Compress
    } catch {
        @{ available = $false; error = $_.Exception.Message } | ConvertTo-Json -Compress
    }
    """
    res = run_powershell_json(script)
    if not res:
        return {'available': False, 'findings': ['Unable to read Windows Firewall configuration']}

    profiles = res.get('profiles', [])
    findings = []
    for prof in profiles:
        if not prof.get('enabled'):
            findings.append(f"Firewall profile '{prof.get('name')}' is DISABLED")

    return {
        'available': res.get('available', False),
        'profiles': profiles,
        'findings': findings
    }


def get_uac_and_security_registry() -> dict[str, Any]:
    """Inspect UAC and local security registry settings."""
    findings = []
    uac_enabled = True
    admin_consent = 5

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System") as key:
            try:
                enable_lua, _ = winreg.QueryValueEx(key, "EnableLUA")
                uac_enabled = bool(enable_lua)
            except FileNotFoundError:
                pass
            try:
                admin_consent, _ = winreg.QueryValueEx(key, "ConsentPromptBehaviorAdmin")
            except FileNotFoundError:
                pass
    except Exception as exc:
        return {'available': False, 'error': str(exc)}

    if not uac_enabled:
        findings.append("CRITICAL: User Account Control (UAC) is completely disabled in registry (EnableLUA=0)")
    elif admin_consent == 0:
        findings.append("UAC is configured to elevate without prompting (ConsentPromptBehaviorAdmin=0)")

    return {
        'available': True,
        'uac_enabled': uac_enabled,
        'admin_prompt_behavior': admin_consent,
        'findings': findings
    }


def get_secure_boot_and_bitlocker() -> dict[str, Any]:
    """Inspect Secure Boot and BitLocker drive encryption status."""
    script = """
    $sb = $false
    try { $sb = Confirm-SecureBootUEFI } catch { $sb = $false }
    $bl = @()
    try {
        $vols = Get-BitLockerVolume -ErrorAction SilentlyContinue
        foreach ($v in $vols) {
            $bl += @{
                mount_point = $v.MountPoint
                protection_status = [string]$v.ProtectionStatus
                encryption_percentage = [float]$v.EncryptionPercentage
            }
        }
    } catch {}
    @{ secure_boot = $sb; bitlocker = $bl } | ConvertTo-Json -Compress
    """
    res = run_powershell_json(script) or {}
    findings = []
    if res.get('secure_boot') is False:
        findings.append("Secure Boot is not enabled or not supported on this system firmware")

    bitlocker_vols = res.get('bitlocker', [])
    for b in bitlocker_vols:
        if b.get('protection_status') != 'On':
            findings.append(f"Drive {b.get('mount_point')} encryption protection status: {b.get('protection_status')}")

    return {
        'secure_boot_enabled': res.get('secure_boot', False),
        'bitlocker_volumes': bitlocker_vols,
        'findings': findings
    }


def audit_startup_apps() -> list[dict[str, str]]:
    """Enumerate configured startup applications from Run registry keys."""
    startup_items = []
    locations = [
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Run"),
    ]

    for root, path in locations:
        try:
            with winreg.OpenKey(root, path) as key:
                count = winreg.QueryInfoKey(key)[1]
                for i in range(count):
                    try:
                        name, val, _ = winreg.EnumValue(key, i)
                        startup_items.append({'name': name, 'command': str(val), 'location': 'HKCU Run' if root == winreg.HKEY_CURRENT_USER else 'HKLM Run'})
                    except OSError:
                        pass
        except OSError:
            pass

    return startup_items


def audit_suspicious_processes() -> list[dict[str, Any]]:
    """Scan running processes for executables located in Temp or unusual user paths."""
    suspicious = []
    temp_dir = os.environ.get('TEMP', '').lower()
    appdata_dir = os.environ.get('APPDATA', '').lower()

    for p in psutil.process_iter(['pid', 'name', 'exe', 'cmdline', 'cpu_percent', 'memory_percent']):
        try:
            exe = str(p.info.get('exe') or '').lower()
            name = str(p.info.get('name') or '').lower()
            if not exe:
                continue

            # Process running directly from %TEMP%
            if temp_dir and exe.startswith(temp_dir):
                suspicious.append({
                    'pid': p.info['pid'],
                    'name': p.info['name'],
                    'exe': p.info['exe'],
                    'reason': 'Process is running from Windows temporary directory (%TEMP%)'
                })
            # Process masquerading as system binary outside system32
            elif name in {'svchost.exe', 'csrss.exe', 'lsass.exe', 'smss.exe', 'services.exe'} and 'system32' not in exe:
                suspicious.append({
                    'pid': p.info['pid'],
                    'name': p.info['name'],
                    'exe': p.info['exe'],
                    'reason': f"Suspicious binary name '{name}' located outside System32"
                })
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

    return suspicious


def audit_suspicious_temp_files() -> list[dict[str, Any]]:
    """Check for executable files recently written to %TEMP%."""
    temp_path = Path(os.environ.get('TEMP', r'C:\Users\Default\AppData\Local\Temp'))
    executables = []
    if temp_path.is_dir():
        try:
            for item in temp_path.glob('*.*'):
                if item.suffix.lower() in {'.exe', '.dll', '.scr', '.bat', '.ps1', '.vbs'}:
                    try:
                        st = item.stat()
                        executables.append({
                            'name': item.name,
                            'path': str(item),
                            'size': st.st_size,
                            'mtime': st.st_mtime
                        })
                    except OSError:
                        pass
                if len(executables) >= 20:
                    break
        except Exception:
            pass
    return executables


def get_system_security_report() -> dict[str, Any]:
    """Compile comprehensive read-only Windows Security Health Report."""
    defender = get_defender_status()
    firewall = get_firewall_status()
    registry_sec = get_uac_and_security_registry()
    boot_sec = get_secure_boot_and_bitlocker()
    startup = audit_startup_apps()
    suspicious_procs = audit_suspicious_processes()
    temp_exes = audit_suspicious_temp_files()

    all_findings = []
    all_findings.extend(defender.get('findings', []))
    all_findings.extend(firewall.get('findings', []))
    all_findings.extend(registry_sec.get('findings', []))
    all_findings.extend(boot_sec.get('findings', []))

    for p in suspicious_procs:
        all_findings.append(f"Process warning: PID {p['pid']} ({p['name']}): {p['reason']}")

    if temp_exes:
        all_findings.append(f"Found {len(temp_exes)} executable or script file(s) in %TEMP% folder")

    # Overall Health Score (0 - 100)
    score = 100
    if not defender.get('realtime_protection'):
        score -= 40
    if defender.get('signature_age_days', 0) > 7:
        score -= 15
    if not registry_sec.get('uac_enabled'):
        score -= 25
    if any('DISABLED' in f for f in firewall.get('findings', [])):
        score -= 20
    if suspicious_procs:
        score -= 20 * len(suspicious_procs)
    score = max(0, min(100, score))

    status = 'Healthy' if score >= 80 else ('Warning' if score >= 50 else 'High Risk')

    return {
        'status': status,
        'health_score': score,
        'defender': defender,
        'firewall': firewall,
        'uac_and_registry': registry_sec,
        'secure_boot_bitlocker': boot_sec,
        'startup_apps_count': len(startup),
        'startup_apps': startup[:25],
        'suspicious_processes': suspicious_procs,
        'suspicious_temp_files': temp_exes[:10],
        'findings': all_findings,
        'read_only': True,
        'disclaimer': 'Read-only Windows security audit. No system settings were modified.'
    }
