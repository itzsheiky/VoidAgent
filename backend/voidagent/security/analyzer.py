"""Layered static analysis engine for malware, suspicious files, and scripts."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import zipfile
from pathlib import Path
from typing import Any

# Optional YARA and PEfile
try:
    import yara
    _YARA_AVAILABLE = True
except ImportError:
    yara = None
    _YARA_AVAILABLE = False

try:
    import pefile
    _PEFILE_AVAILABLE = True
except ImportError:
    pefile = None
    _PEFILE_AVAILABLE = False


# Extension classifications
EXECUTABLE_EXTS = {'.exe', '.dll', '.msi', '.scr', '.sys', '.cpl', '.drv', '.ocx', '.efi'}
SCRIPT_EXTS = {'.ps1', '.bat', '.cmd', '.vbs', '.vbe', '.js', '.jse', '.wsf', '.wsh', '.hta', '.py', '.sh', '.bash'}
SHORTCUT_EXTS = {'.lnk', '.pif', '.url'}
ARCHIVE_EXTS = {'.zip', '.rar', '.7z', '.tar', '.gz', '.bz2', '.xz', '.cab', '.iso', '.img', '.apk', '.jar'}
DOCUMENT_EXTS = {'.pdf', '.doc', '.docx', '.docm', '.xls', '.xlsx', '.xlsm', '.ppt', '.pptx', '.pptm', '.rtf', '.odt', '.ods'}
IMAGE_EXTS = {'.png', '.jpg', '.jpeg', '.gif', '.bmp', '.webp', '.svg', '.ico', '.tiff'}


# Built-in YARA Rules
BUILTIN_YARA_RULES = r"""
rule EICAR_Antivirus_Test {
    meta:
        description = "Standard EICAR Anti-Virus Test File"
        severity = "Confirmed"
    strings:
        $eicar = { 58 35 4F 21 50 25 40 41 50 5B 34 5C 50 5A 58 35 34 28 50 5E 29 37 43 43 29 37 7D 24 45 49 43 41 52 2D 53 54 41 4E 44 41 52 44 2D 41 4E 54 49 56 49 52 55 53 2D 54 45 53 54 2D 46 49 4C 45 21 24 48 2B 48 2A }
    condition:
        $eicar
}

rule PowerShell_DownloadCradle {
    meta:
        description = "PowerShell WebClient Download and Execute Cradle"
        severity = "Heuristic"
    strings:
        $wc1 = "Net.WebClient" nocase
        $wc2 = "DownloadString" nocase
        $wc3 = "DownloadFile" nocase
        $iex1 = "Invoke-Expression" nocase
        $iex2 = "IEX" nocase
        $enc1 = "-EncodedCommand" nocase
        $enc2 = "-enc" nocase
    condition:
        ($wc1 and ($wc2 or $wc3) and ($iex1 or $iex2)) or ($enc1 or $enc2)
}

rule Suspicious_Ransomware_Note {
    meta:
        description = "Common Ransomware Ransom Note Signatures"
        severity = "Heuristic"
    strings:
        $r1 = "all your files have been encrypted" nocase
        $r2 = "your personal files are encrypted" nocase
        $r3 = "send bitcoin to" nocase
        $r4 = "decrypt your files" nocase
        $r5 = "TOR browser" nocase
    condition:
        2 of ($r*)
}

rule Suspicious_WebShell {
    meta:
        description = "WebShell command execution patterns"
        severity = "Heuristic"
    strings:
        $s1 = "eval(base64_decode(" nocase
        $s2 = "system($_GET[" nocase
        $s3 = "passthru($_POST[" nocase
        $s4 = "shell_exec($_REQUEST[" nocase
    condition:
        any of ($s*)
}

rule Suspicious_Reverse_Shell {
    meta:
        description = "Common Reverse Shell Command Lines"
        severity = "Heuristic"
    strings:
        $rev1 = "/bin/sh -i >& /dev/tcp/" nocase
        $rev2 = "bash -i >& /dev/tcp/" nocase
        $rev3 = "nc -e /bin/sh" nocase
        $rev4 = "cmd.exe /c powershell" nocase
    condition:
        any of ($rev*)
}
"""

_COMPILED_YARA = None
if _YARA_AVAILABLE:
    try:
        _COMPILED_YARA = yara.compile(source=BUILTIN_YARA_RULES)
    except Exception:
        _COMPILED_YARA = None


def calculate_entropy(data: bytes) -> float:
    """Calculate Shannon entropy for data (0.0 to 8.0)."""
    if not data:
        return 0.0
    freq = [0] * 256
    for b in data:
        freq[b] += 1
    total = len(data)
    entropy = 0.0
    for count in freq:
        if count > 0:
            p = count / total
            entropy -= p * math.log2(p)
    return round(entropy, 3)


def calculate_hashes(path: Path) -> dict[str, str]:
    """Calculate MD5, SHA-1, SHA-256, and SHA-512 in chunks."""
    h_md5 = hashlib.md5()
    h_sha1 = hashlib.sha1()
    h_sha256 = hashlib.sha256()
    h_sha512 = hashlib.sha512()

    with path.open('rb') as f:
        while chunk := f.read(65536):
            h_md5.update(chunk)
            h_sha1.update(chunk)
            h_sha256.update(chunk)
            h_sha512.update(chunk)

    return {
        'md5': h_md5.hexdigest(),
        'sha1': h_sha1.hexdigest(),
        'sha256': h_sha256.hexdigest(),
        'sha512': h_sha512.hexdigest()
    }


def identify_magic_type(head: bytes, path: Path | None = None) -> str:
    """Identify the actual file type using signatures / magic bytes."""
    if head.startswith(b'MZ'):
        return 'Windows executable'
    if head.startswith(b'\x7fELF'):
        return 'Linux ELF executable'
    if head.startswith((b'\xfe\xed\xfa\xce', b'\xfe\xed\xfa\xcf', b'\xce\xfa\xed\xfe', b'\xcf\xfa\xed\xfe')):
        return 'macOS Mach-O executable'
    if head.startswith(b'%PDF-'):
        return 'PDF'
    if head.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'PNG image'
    if head.startswith(b'\xff\xd8\xff'):
        return 'JPEG image'
    if head.startswith(b'GIF87a') or head.startswith(b'GIF89a'):
        return 'GIF image'
    if head.startswith(b'RIFF') and len(head) >= 12 and head[8:12] == b'WEBP':
        return 'WebP image'
    if head.startswith(b'BM'):
        return 'BMP image'
    if head.startswith(b'Rar!\x1a\x07'):
        return 'RAR archive'
    if head.startswith(b'7z\xbc\xaf\x27\x1c'):
        return '7-Zip archive'
    if head.startswith(b'\x1f\x8b'):
        return 'Gzip archive'
    if head.startswith(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'):
        return 'Legacy Office document / MSI'
    if head.startswith(b'\x4c\x00\x00\x00\x01\x14\x02\x00'):
        return 'Windows shortcut'
    if head.startswith(b'PK\x03\x04') or head.startswith(b'PK\x05\x06') or head.startswith(b'PK\x07\x08'):
        if path and path.is_file():
            try:
                with zipfile.ZipFile(path, 'r') as zf:
                    names = {n.lower() for n in zf.namelist()}
                    if any(n.startswith('word/') for n in names):
                        return 'Office Word document (DOCX/DOCM)'
                    if any(n.startswith('xl/') for n in names):
                        return 'Office Excel spreadsheet (XLSX/XLSM)'
                    if any(n.startswith('ppt/') for n in names):
                        return 'Office PowerPoint (PPTX/PPTM)'
                    if 'androidmanifest.xml' in names:
                        return 'Android APK'
                    if 'meta-inf/manifest.mf' in names:
                        return 'Java JAR'
            except Exception:
                pass
        return 'ZIP / Office / APK archive'

    # Check for text / script formats
    prefix = head[:512].decode('utf-8', errors='ignore').strip()
    if prefix.startswith('#!'):
        return 'script'
    if any(re.search(pat, prefix, re.I) for pat in [r'^\s*<\?xml', r'^\s*<svg']):
        return 'SVG image'
    if any(re.search(pat, prefix, re.I) for pat in [r'^\s*<!doctype html', r'^\s*<html']):
        return 'HTML document'
    if any(re.search(pat, prefix, re.I) for pat in [r'\bparam\s*\(', r'\$PSVersionTable', r'\bSet-ExecutionPolicy']):
        return 'PowerShell script'
    if any(re.search(pat, prefix, re.I) for pat in [r'^\s*@echo\s+(?:off|on)', r'^\s*rem\b', r'^\s*setlocal\b']):
        return 'Batch script'
    if any(re.search(pat, prefix) for pat in [r'^\s*import\s+[a-z_]', r'^\s*from\s+[a-z_].+import', r'^\s*def\s+[a-z_]']):
        return 'Python script'

    return 'unknown'


def analyze_pe(path: Path) -> dict[str, Any]:
    """Parse PE headers, sections, and suspicious imports using pefile."""
    if not _PEFILE_AVAILABLE:
        return {'available': False, 'reason': 'pefile library unavailable'}

    try:
        pe = pefile.PE(str(path), fast_load=True)
        pe.parse_data_directories(directories=[
            pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_IMPORT'],
            pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_SECURITY'],
            pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_RESOURCE'],
        ])
    except Exception as exc:
        return {'available': False, 'reason': f'Not a valid PE or failed to parse: {exc}'}

    try:
        machine = hex(pe.FILE_HEADER.Machine)
        machine_name = pefile.MACHINE_TYPE.get(pe.FILE_HEADER.Machine, machine)
        subsystem = getattr(pe.OPTIONAL_HEADER, 'Subsystem', 0)
        subsystem_name = pefile.SUBSYSTEM_TYPE.get(subsystem, str(subsystem))
        compile_time = pe.FILE_HEADER.TimeDateStamp

        sections = []
        suspicious_sections = []
        for s in pe.sections:
            name = s.Name.decode('utf-8', errors='ignore').strip('\x00')
            entropy = s.get_entropy()
            raw_size = s.SizeOfRawData
            virt_size = s.Misc_VirtualSize
            characteristics = s.Characteristics
            is_writable = bool(characteristics & 0x80000000)
            is_executable = bool(characteristics & 0x20000000)
            is_wx = is_writable and is_executable

            entry = {
                'name': name,
                'entropy': round(entropy, 3),
                'raw_size': raw_size,
                'virtual_size': virt_size,
                'writable': is_writable,
                'executable': is_executable,
                'writable_and_executable': is_wx,
            }
            sections.append(entry)

            if is_wx:
                suspicious_sections.append(f'Section {name} is both writable and executable (W+X)')
            if any(name.lower().startswith(packer) for packer in ['.upx', 'upx', '.aspack', '.themida', '.vmp']):
                suspicious_sections.append(f'Section {name} indicates known packer / crypter')
            if entropy > 7.2:
                suspicious_sections.append(f'Section {name} has very high entropy ({entropy:.2f}), likely packed/encrypted')

        # Suspicious APIs
        SUSPICIOUS_APIS = {
            'Process Injection': {'VirtualAlloc', 'VirtualAllocEx', 'VirtualProtect', 'VirtualProtectEx',
                                  'WriteProcessMemory', 'CreateRemoteThread', 'NtMapViewOfSection', 'QueueUserAPC'},
            'Anti-Debugging': {'IsDebuggerPresent', 'CheckRemoteDebuggerPresent', 'OutputDebugStringA',
                               'NtQueryInformationProcess', 'FindWindowA', 'GetTickCount'},
            'Network & Download': {'URLDownloadToFileA', 'URLDownloadToFileW', 'InternetOpenA', 'InternetOpenW',
                                   'InternetConnectA', 'HttpSendRequestA', 'WSAStartup', 'socket', 'connect'},
            'Persistence & Registry': {'RegSetValueExA', 'RegSetValueExW', 'RegCreateKeyExA', 'CreateServiceA',
                                       'OpenSCManagerA'},
            'Credential Access': {'GetAsyncKeyState', 'SetWindowsHookExA', 'CryptUnprotectData', 'LsaEnumerateLogonSessions'},
            'Command Execution': {'WinExec', 'ShellExecuteA', 'ShellExecuteW', 'CreateProcessA', 'CreateProcessW'}
        }

        detected_apis = {}
        total_imports = 0
        if hasattr(pe, 'DIRECTORY_ENTRY_IMPORT'):
            for entry in pe.DIRECTORY_ENTRY_IMPORT:
                dll_name = entry.dll.decode('utf-8', errors='ignore') if entry.dll else 'unknown'
                for imp in entry.imports:
                    total_imports += 1
                    if imp.name:
                        func_name = imp.name.decode('utf-8', errors='ignore')
                        for category, apis in SUSPICIOUS_APIS.items():
                            if func_name in apis:
                                detected_apis.setdefault(category, []).append(f"{func_name} ({dll_name})")

        return {
            'available': True,
            'machine': str(machine_name),
            'subsystem': str(subsystem_name),
            'compile_timestamp': compile_time,
            'section_count': len(sections),
            'sections': sections,
            'suspicious_sections': suspicious_sections,
            'total_imports': total_imports,
            'suspicious_imports': detected_apis,
            'is_packed_likely': len(suspicious_sections) > 0 or any(s['entropy'] > 7.1 for s in sections)
        }
    except Exception as exc:
        return {'available': False, 'reason': str(exc)}
    finally:
        try:
            pe.close()
        except Exception:
            pass


def extract_embedded_indicators(content: bytes) -> dict[str, list[str]]:
    """Extract embedded URLs, IP addresses, and suspicious strings from binary data."""
    text_ascii = ''.join(chr(b) if 32 <= b <= 126 else '\n' for b in content)

    # Regex extract URLs
    urls = sorted(set(re.findall(r'https?://[a-zA-Z0-9_\-\.:/%?&=#+]+', text_ascii, re.I)))[:25]

    # Regex extract IPv4 addresses (exclude local loopback/zeros)
    raw_ips = set(re.findall(r'\b(?:\d{1,3}\.){3}\d{1,3}\b', text_ascii))
    valid_ips = []
    for ip in raw_ips:
        parts = ip.split('.')
        if len(parts) == 4 and all(0 <= int(p) <= 255 for p in parts):
            if not ip.startswith(('0.', '127.', '255.')):
                valid_ips.append(ip)

    # Suspicious keywords
    keywords = []
    lower = text_ascii.lower()
    for kw in ['powershell', 'cmd.exe', 'vssadmin', 'bcdedit', 'mimikatz', 'bitcoin', 'ransom', 'payload',
               'downloader', 'keylogger', 'inject', 'shellcode']:
        if kw in lower:
            keywords.append(kw)

    return {
        'urls': urls,
        'ips': sorted(valid_ips)[:25],
        'keywords': sorted(set(keywords))
    }


def analyze_office_macros(path: Path) -> dict[str, Any]:
    """Inspect DOCX, XLSX, PPTX, or OLE files for suspicious embedded macros."""
    findings = []
    has_macros = False
    vba_streams = []

    try:
        # Check ZIP-based Office files
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path, 'r') as zf:
                for name in zf.namelist():
                    lower = name.lower()
                    if 'vbaproject.bin' in lower or 'vba/' in lower or 'macros/' in lower:
                        has_macros = True
                        vba_streams.append(name)
                        try:
                            vba_data = zf.read(name)
                            vba_text = vba_data.decode('latin-1', errors='ignore')
                            # Check auto-exec triggers
                            for trigger in ['AutoOpen', 'Auto_Open', 'Document_Open', 'Workbook_Open', 'AutoExec']:
                                if trigger.lower() in vba_text.lower():
                                    findings.append(f"Auto-executing macro trigger detected: {trigger}")
                            # Check dangerous functions
                            for func in ['Shell', 'WScript.Shell', 'CreateObject', 'Environ', 'CallByName']:
                                if func.lower() in vba_text.lower():
                                    findings.append(f"Suspicious macro capability detected: {func}")
                        except Exception:
                            pass
        else:
            # Check OLE Compound Document
            with path.open('rb') as f:
                head = f.read(1024 * 1024)
                if b'Attribut' in head or b'VBA' in head or b'_VBA_PROJECT' in head:
                    has_macros = True
                    findings.append("Legacy OLE macro streams detected")
    except Exception as exc:
        return {'checked': False, 'has_macros': False, 'findings': [f"Macro check error: {exc}"]}

    return {
        'checked': True,
        'has_macros': has_macros,
        'vba_streams': vba_streams,
        'findings': findings
    }


def analyze_script(content: bytes, ext: str) -> dict[str, Any]:
    """Analyze scripts for obfuscation, encoded commands, and dangerous execution."""
    findings = []
    text = content.decode('utf-8', errors='ignore')
    lower = text.lower()

    if ext in {'.ps1', '.bat', '.cmd'}:
        if '-encodedcommand' in lower or '-enc ' in lower:
            findings.append("PowerShell uses encoded/obfuscated command line parameter (-EncodedCommand)")
        if 'invoke-expression' in lower or 'iex ' in lower or 'iex(' in lower:
            findings.append("Script uses Invoke-Expression (IEX) to dynamically execute strings")
        if 'downloadstring' in lower or 'downloadfile' in lower:
            findings.append("Script contains WebClient network download method")
        if 'bypass' in lower and 'executionpolicy' in lower:
            findings.append("Script attempts to bypass Windows ExecutionPolicy")
        if 'windowstyle hidden' in lower:
            findings.append("Script attempts to run with hidden window")
        if 'vssadmin delete shadows' in lower or 'wmic shadowcopy delete' in lower:
            findings.append("Script attempts to delete Volume Shadow Copies (Ransomware behavior)")

    if ext in {'.js', '.vbs', '.vbe', '.hta'}:
        if 'eval(' in lower:
            findings.append("Script uses eval() to execute dynamic code")
        if 'wscript.shell' in lower or 'shell.application' in lower:
            findings.append("Script accesses Windows Shell automation objects")
        if 'adodb.stream' in lower:
            findings.append("Script accesses ADODB.Stream (often used to drop binary payloads)")
        if 'unescape(' in lower or 'fromcharcode' in lower:
            findings.append("Script uses character unescaping/decoding obfuscation")

    return {
        'findings': findings,
        'is_suspicious': len(findings) > 0
    }


def inspect_archive(path: Path) -> dict[str, Any]:
    """Safely inspect archive table of contents without extracting."""
    if not zipfile.is_zipfile(path):
        return {'checked': False, 'reason': 'Not a standard ZIP archive'}

    total_uncompressed = 0
    total_compressed = 0
    dangerous_files = []
    path_traversal = []
    file_count = 0

    try:
        with zipfile.ZipFile(path, 'r') as zf:
            infolist = zf.infolist()
            file_count = len(infolist)
            for info in infolist:
                total_uncompressed += info.file_size
                total_compressed += info.compress_size
                name = info.filename
                # Check path traversal
                if '..' in name or name.startswith(('/', '\\')) or (len(name) > 1 and name[1] == ':'):
                    path_traversal.append(name)
                # Check dangerous extensions inside
                suffix = Path(name).suffix.lower()
                if suffix in EXECUTABLE_EXTS or suffix in SCRIPT_EXTS or suffix in SHORTCUT_EXTS:
                    dangerous_files.append(name)

        ratio = (total_uncompressed / max(1, total_compressed)) if total_compressed else 1.0
        is_bomb = (ratio > 100.0 and total_uncompressed > 50_000_000) or file_count > 10_000

        findings = []
        if dangerous_files:
            findings.append(f"Archive contains {len(dangerous_files)} executable or script file(s): {', '.join(dangerous_files[:5])}")
        if path_traversal:
            findings.append(f"Archive contains path traversal filenames (Zip-Slip vulnerability): {', '.join(path_traversal[:3])}")
        if is_bomb:
            findings.append(f"Potential zip bomb: compression ratio {ratio:.1f}:1 with uncompressed size {total_uncompressed / (1024*1024):.1f} MB")

        return {
            'checked': True,
            'file_count': file_count,
            'compressed_size': total_compressed,
            'uncompressed_size': total_uncompressed,
            'compression_ratio': round(ratio, 2),
            'dangerous_files': dangerous_files[:30],
            'path_traversal_detected': len(path_traversal) > 0,
            'is_bomb': is_bomb,
            'findings': findings
        }
    except Exception as exc:
        return {'checked': False, 'reason': str(exc)}


def inspect_lnk(path: Path) -> dict[str, Any]:
    """Inspect Windows Shortcut (.lnk) targets and arguments."""
    try:
        content = path.read_bytes()
        # Find printable strings in LNK
        strings = re.findall(rb'[a-zA-Z0-9_\\\-:\. ]{4,}', content)
        decoded = [s.decode('latin-1', errors='ignore') for s in strings]
        findings = []
        suspicious_target = False
        for s in decoded:
            low = s.lower()
            if any(tool in low for tool in ['powershell.exe', 'cmd.exe', 'mshta.exe', 'rundll32.exe', 'wscript.exe', 'cscript.exe']):
                suspicious_target = True
                findings.append(f"Shortcut references command execution tool: {s}")
            if '-enc' in low or 'http://' in low or 'https://' in low:
                findings.append(f"Shortcut contains suspicious arguments or URL: {s}")
        return {
            'checked': True,
            'is_suspicious': suspicious_target,
            'findings': findings
        }
    except Exception as exc:
        return {'checked': False, 'reason': str(exc)}


def check_authenticode(path: Path) -> dict[str, Any]:
    """Check Windows Authenticode digital signature."""
    if os.name != 'nt':
        return {'status': 'unavailable', 'reason': 'Windows Authenticode is unavailable on non-Windows'}

    script = ("$ErrorActionPreference='Stop'; "
              "$p=[Console]::In.ReadToEnd(); "
              "$s=Get-AuthenticodeSignature -LiteralPath $p; "
              "@{status=[string]$s.Status; signer=[string]$s.SignerCertificate.Subject; "
              "issuer=[string]$s.SignerCertificate.Issuer} | ConvertTo-Json -Compress")
    errors = []
    # Windows PowerShell can be installed while its Security module cannot load.
    # Try PowerShell 7 as well, but never turn a failed query into an empty verdict.
    for executable in ('powershell.exe', 'pwsh.exe'):
        if not shutil.which(executable):
            continue
        try:
            result = subprocess.run([executable, '-NoProfile', '-NonInteractive', '-Command', script],
                                    input=str(path), text=True, capture_output=True, timeout=8,
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if result.returncode or result.stderr.strip():
                errors.append(f'{executable}: {result.stderr.strip()[-200:] or "query failed"}')
                continue
            value = json.loads(result.stdout)
            if isinstance(value, dict) and value.get('status'):
                return value
            errors.append(f'{executable}: signature status was empty')
        except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
            errors.append(f'{executable}: {exc}')
    return {'status': 'unavailable', 'reason': '; '.join(errors)[-400:] or 'PowerShell unavailable'}


def run_yara(path: Path) -> list[dict[str, Any]]:
    """Scan file with compiled YARA rules."""
    if not _COMPILED_YARA:
        return []
    try:
        matches = _COMPILED_YARA.match(str(path))
        return [{'rule': m.rule, 'meta': m.meta, 'tags': m.tags} for m in matches]
    except Exception:
        return []


def inspect_file_deep(path: Path) -> dict[str, Any]:
    """Comprehensive, layered static analysis of a file without executing it."""
    path = path.resolve()
    if not path.is_file():
        raise ValueError(f"File not found: {path}")

    stat = path.stat()
    size = stat.st_size
    suffix = path.suffix.lower()

    # Calculate multi-hashes
    hashes = calculate_hashes(path)

    # Read head bytes for magic identification
    with path.open('rb') as f:
        head = f.read(8192)

    kind = identify_magic_type(head, path)

    # Calculate overall entropy on initial chunk (up to 1MB)
    with path.open('rb') as f:
        sample_chunk = f.read(1024 * 1024)
    overall_entropy = calculate_entropy(sample_chunk)

    confirmed_detections = []
    heuristic_indicators = []

    # 1. YARA Scanning
    yara_matches = run_yara(path)
    for match in yara_matches:
        rule_name = match.get('rule', '')
        severity = match.get('meta', {}).get('severity', 'Heuristic')
        desc = match.get('meta', {}).get('description', rule_name)
        msg = f"YARA detection [{rule_name}]: {desc}"
        if severity == 'Confirmed':
            confirmed_detections.append(msg)
        else:
            heuristic_indicators.append(msg)

    # 1b. Direct standard signatures check (EICAR, etc.)
    if b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE" in sample_chunk:
        if not any("EICAR" in d for d in confirmed_detections):
            confirmed_detections.append("Standard EICAR Anti-Virus Test File Signature Detected")

    # 2. Extension Mismatch Detection
    if kind == 'Windows executable' and suffix not in {'.exe', '.dll', '.sys', '.scr', '.cpl'}:
        heuristic_indicators.append(f"Executable content does not match the filename extension (Header: {kind}, Extension: {suffix})")
    if suffix in IMAGE_EXTS and kind not in {'PNG image', 'JPEG image', 'GIF image', 'WebP image', 'BMP image', 'SVG image'}:
        heuristic_indicators.append(f"Advertised image extension '{suffix}' does not match file header ({kind})")
    if suffix in {'.pdf'} and kind != 'PDF':
        heuristic_indicators.append(f"Advertised PDF document does not match file header ({kind})")

    # 3. Double Extension Detection (e.g., photo.jpg.exe, invoice.pdf.scr)
    name_parts = path.name.split('.')
    if len(name_parts) >= 3:
        inner_ext = '.' + name_parts[-2].lower()
        if suffix in EXECUTABLE_EXTS or suffix in SCRIPT_EXTS:
            if inner_ext in DOCUMENT_EXTS or inner_ext in IMAGE_EXTS or inner_ext in ARCHIVE_EXTS:
                heuristic_indicators.append(f"Dangerous double extension detected: '{inner_ext}{suffix}' (Deceptive naming)")

    # 4. Entropy Alert
    if overall_entropy > 7.1 and suffix in EXECUTABLE_EXTS:
        heuristic_indicators.append(f"High file entropy ({overall_entropy:.2f} / 8.0) indicates packing or encryption")

    # 5. PE Analysis
    pe_result = {'available': False}
    if kind == 'Windows executable' or suffix in {'.exe', '.dll', '.sys', '.scr'}:
        pe_result = analyze_pe(path)
        if pe_result.get('available'):
            for sec_warn in pe_result.get('suspicious_sections', []):
                heuristic_indicators.append(f"PE structure: {sec_warn}")
            susp_imports = pe_result.get('suspicious_imports', {})
            for category, apis in susp_imports.items():
                heuristic_indicators.append(f"PE imports dangerous Win32 APIs for {category}: {', '.join(apis[:3])}")

    # 6. Authenticode Digital Signature
    signature_result = check_authenticode(path)
    if signature_result.get('status') == 'NotSigned' and suffix in EXECUTABLE_EXTS:
        heuristic_indicators.append("Binary is not digitally signed by a verified publisher")
    elif signature_result.get('status') in {'HashMismatch', 'NotTrusted'}:
        heuristic_indicators.append(f"Digital signature warning: {signature_result.get('status')}")

    # 7. Document Macro Analysis
    macro_result = {'checked': False}
    if suffix in DOCUMENT_EXTS:
        macro_result = analyze_office_macros(path)
        for mw in macro_result.get('findings', []):
            heuristic_indicators.append(f"Document analysis: {mw}")

    # 8. Script Analysis
    script_result = {'checked': False}
    if suffix in SCRIPT_EXTS:
        script_result = analyze_script(sample_chunk, suffix)
        for sw in script_result.get('findings', []):
            heuristic_indicators.append(f"Script analysis: {sw}")

    # 9. Archive Inspection
    archive_result = {'checked': False}
    if suffix in ARCHIVE_EXTS:
        archive_result = inspect_archive(path)
        for aw in archive_result.get('findings', []):
            heuristic_indicators.append(f"Archive inspection: {aw}")

    # 10. Shortcut Inspection
    lnk_result = {'checked': False}
    if suffix in SHORTCUT_EXTS:
        lnk_result = inspect_lnk(path)
        for lw in lnk_result.get('findings', []):
            heuristic_indicators.append(f"Shortcut analysis: {lw}")

    # 11. Extract Strings & Embedded URLs / IPs
    embedded = extract_embedded_indicators(sample_chunk)
    if suffix in EXECUTABLE_EXTS and embedded['urls']:
        heuristic_indicators.append(f"Binary contains embedded HTTP/HTTPS URLs: {', '.join(embedded['urls'][:3])}")

    # Combine findings
    all_findings = confirmed_detections + heuristic_indicators

    # Determine structured assessment
    if confirmed_detections:
        assessment = "Confirmed threat detection"
    elif heuristic_indicators:
        assessment = "Suspicious indicators"
    else:
        assessment = "No threats detected; safety cannot be guaranteed"

    return {
        'path': str(path),
        'filename': path.name,
        'size': size,
        'md5': hashes['md5'],
        'sha1': hashes['sha1'],
        'sha256': hashes['sha256'],
        'sha512': hashes['sha512'],
        'true_type': kind,
        'extension': suffix,
        'entropy': overall_entropy,
        'signature': signature_result,
        'pe_analysis': pe_result,
        'macro_analysis': macro_result,
        'script_analysis': script_result,
        'archive_analysis': archive_result,
        'lnk_analysis': lnk_result,
        'embedded_indicators': embedded,
        'yara_matches': yara_matches,
        'confirmed_detections': confirmed_detections,
        'heuristic_indicators': heuristic_indicators,
        'findings': all_findings,
        'assessment': assessment,
        'defender_scan': 'Not run; use the separate approved Defender custom scan',
        'safe_to_open': False,
        'executed': False,
        'uploaded': False,
        'deleted': False
    }
