"""Defensive network security monitoring workspace: active connections, listening ports, and DNS."""
from __future__ import annotations

import os
from pathlib import Path
import re
import socket
import subprocess
from typing import Any

import psutil


HIGH_RISK_PORTS = {
    445: 'SMB (File Sharing / EternalBlue target)',
    135: 'RPC Endpoint Mapper',
    139: 'NetBIOS Session Service',
    3389: 'RDP (Remote Desktop Protocol)',
    5900: 'VNC Remote Access',
    23: 'Telnet (Unencrypted remote shell)',
    21: 'FTP (Unencrypted file transfer)',
    4444: 'Metasploit default listener port',
    1337: 'Common hacker / backdoor port',
    6667: 'IRC (Often used for botnet C2)',
}


def get_active_connections() -> list[dict[str, Any]]:
    """Enumerate current active TCP and UDP network connections with process details."""
    connections = []
    seen = set()

    for conn in psutil.net_connections(kind='inet'):
        if conn.status == 'NONE' or not conn.raddr:
            continue

        l_ip, l_port = conn.laddr.ip, conn.laddr.port
        r_ip, r_port = conn.raddr.ip, conn.raddr.port
        pid = conn.pid
        status = conn.status

        # Deduplicate
        key = (l_ip, l_port, r_ip, r_port, pid)
        if key in seen:
            continue
        seen.add(key)

        p_name = 'System / Unknown'
        p_exe = ''
        if pid:
            try:
                proc = psutil.Process(pid)
                p_name = proc.name()
                p_exe = proc.exe()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

        # Indicator check
        indicators = []
        if r_port in HIGH_RISK_PORTS:
            indicators.append(f"Connection to high-risk port {r_port} ({HIGH_RISK_PORTS[r_port]})")
        if r_ip.startswith(('10.', '192.168.', '172.16.', '127.')):
            conn_type = 'Local / Private'
        else:
            conn_type = 'External / Internet'

        connections.append({
            'protocol': 'TCP' if conn.type == socket.SOCK_STREAM else 'UDP',
            'local_address': f"{l_ip}:{l_port}",
            'remote_address': f"{r_ip}:{r_port}",
            'remote_ip': r_ip,
            'remote_port': r_port,
            'status': status,
            'pid': pid,
            'process_name': p_name,
            'process_exe': p_exe,
            'connection_type': conn_type,
            'indicators': indicators
        })

    return connections[:150]


def get_listening_ports() -> list[dict[str, Any]]:
    """Enumerate listening ports and bound processes."""
    listening = []
    seen = set()

    for conn in psutil.net_connections(kind='inet'):
        if conn.status != psutil.CONN_LISTEN:
            continue

        l_ip, l_port = conn.laddr.ip, conn.laddr.port
        pid = conn.pid
        key = (l_ip, l_port, pid)
        if key in seen:
            continue
        seen.add(key)

        p_name = 'System'
        if pid:
            try:
                p_name = psutil.Process(pid).name()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

        exposed_public = l_ip in {'0.0.0.0', '::'}
        listening.append({
            'protocol': 'TCP' if conn.type == socket.SOCK_STREAM else 'UDP',
            'address': f"{l_ip}:{l_port}",
            'port': l_port,
            'interface': 'All Interfaces (Public)' if exposed_public else ('Loopback' if l_ip.startswith('127.') else 'Specific'),
            'pid': pid,
            'process_name': p_name,
            'risk_warning': HIGH_RISK_PORTS.get(l_port)
        })

    return sorted(listening, key=lambda x: x['port'])


def get_network_adapters() -> list[dict[str, Any]]:
    """Read network adapter IP, MAC, and speed information."""
    adapters = []
    stats = psutil.net_if_stats()
    addrs = psutil.net_if_addrs()

    for name, addr_list in addrs.items():
        st = stats.get(name)
        ipv4 = []
        mac = ''
        for a in addr_list:
            if a.family == socket.AF_INET:
                ipv4.append(a.address)
            elif getattr(a, 'family', None) == getattr(psutil, 'AF_LINK', -1) or ':' in a.address or '-' in a.address:
                if len(a.address) == 17:
                    mac = a.address

        adapters.append({
            'name': name,
            'is_up': st.isup if st else False,
            'speed_mbps': st.speed if st else 0,
            'ipv4': ipv4,
            'mac': mac
        })

    return adapters


def inspect_dns_and_hosts() -> dict[str, Any]:
    """Inspect configured DNS servers and check Windows hosts file for tampering."""
    dns_servers = []
    if os.name == 'nt':
        try:
            res = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                                  'Get-DnsClientServerAddress -AddressFamily IPv4 | Select-Object -ExpandProperty ServerAddresses | ConvertTo-Json -Compress'],
                                 capture_output=True, text=True, timeout=5,
                                 creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if res.returncode == 0 and res.stdout.strip():
                import json
                parsed = json.loads(res.stdout)
                dns_servers = parsed if isinstance(parsed, list) else [parsed]
        except Exception:
            pass

    # Check hosts file
    hosts_path = Path(r"C:\Windows\System32\drivers\etc\hosts")
    hosts_entries = []
    hosts_findings = []

    if hosts_path.is_file():
        try:
            lines = hosts_path.read_text(encoding='utf-8', errors='ignore').splitlines()
            for line in lines:
                clean = line.strip()
                if clean and not clean.startswith('#'):
                    hosts_entries.append(clean)
                    parts = clean.split()
                    if len(parts) >= 2:
                        ip, domain = parts[0], parts[1].lower()
                        if any(b in domain for b in ['google', 'microsoft', 'apple', 'bank', 'paypal', 'facebook', 'antivirus', 'defender']):
                            hosts_findings.append(f"Suspicious hosts file override: {domain} mapped to {ip}")
        except Exception as exc:
            hosts_findings.append(f"Failed to read hosts file: {exc}")

    return {
        'dns_servers': dns_servers,
        'hosts_entries_count': len(hosts_entries),
        'hosts_findings': hosts_findings
    }


def discover_local_devices() -> list[dict[str, str]]:
    """Defensively query local ARP cache to list discovered devices on local subnet."""
    devices = []
    try:
        res = subprocess.run(['arp', '-a'], capture_output=True, text=True, timeout=4,
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        for line in res.stdout.splitlines():
            match = re.search(r'^\s*([0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3})\s+([0-9a-fA-F\-]{17})\s+(\w+)', line)
            if match:
                ip, mac, kind = match.groups()
                if not ip.endswith('.255') and ip != '255.255.255.255':
                    devices.append({'ip': ip, 'mac': mac.replace('-', ':').upper(), 'type': kind})
    except Exception:
        pass
    return devices


def get_network_security_overview() -> dict[str, Any]:
    """Compile defensive network security dashboard data."""
    conns = get_active_connections()
    listening = get_listening_ports()
    adapters = get_network_adapters()
    dns = inspect_dns_and_hosts()
    devices = discover_local_devices()

    findings = []
    for c in conns:
        findings.extend(c.get('indicators', []))
    for l in listening:
        if l.get('risk_warning') and 'Public' in l['interface']:
            findings.append(f"High risk port {l['port']} ({l['risk_warning']}) is listening on all network interfaces")
    findings.extend(dns.get('hosts_findings', []))

    return {
        'active_connections_count': len(conns),
        'active_connections': conns,
        'listening_ports_count': len(listening),
        'listening_ports': listening,
        'adapters': adapters,
        'dns_and_hosts': dns,
        'local_devices': devices,
        'findings': list(set(findings)),
        'defensive_mode': True,
        'note': 'Defensive observation only. Unfamiliar IP addresses alone are not marked malicious.'
    }
