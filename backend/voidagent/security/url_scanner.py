"""Website and URL security analysis: phishing, homographs, SSL, redirects, and threat reputation."""
from __future__ import annotations

import datetime
import idna
import re
import socket
import ssl
from typing import Any
from urllib.parse import urlparse, urlsplit

import httpx

POPULAR_BRANDS = {
    'google': 'google.com',
    'microsoft': 'microsoft.com',
    'apple': 'apple.com',
    'amazon': 'amazon.com',
    'paypal': 'paypal.com',
    'netflix': 'netflix.com',
    'facebook': 'facebook.com',
    'instagram': 'instagram.com',
    'whatsapp': 'whatsapp.com',
    'twitter': 'twitter.com',
    'x': 'x.com',
    'linkedin': 'linkedin.com',
    'github': 'github.com',
    'gitlab': 'gitlab.com',
    'dropbox': 'dropbox.com',
    'spotify': 'spotify.com',
    'steam': 'steampowered.com',
    'discord': 'discord.com',
    'chase': 'chase.com',
    'bankofamerica': 'bankofamerica.com',
    'wellsfargo': 'wellsfargo.com',
    'citibank': 'citi.com',
    'binance': 'binance.com',
    'coinbase': 'coinbase.com',
}

KNOWN_SHORTENERS = {
    'bit.ly', 'tinyurl.com', 't.co', 'is.gd', 'buff.ly', 'ow.ly', 'rebrand.ly',
    'shorturl.at', 'cutt.ly', 'goo.gl', 'qr.ae', 'rb.gy', 'v.gd'
}

HOMOGRAPH_MAP = {
    'а': 'a', 'с': 'c', 'е': 'e', 'о': 'o', 'р': 'p', 'ѕ': 's', 'і': 'i',
    'ј': 'j', 'х': 'x', 'у': 'y', 'в': 'b', 'һ': 'h', 'к': 'k', 'м': 'm',
    'ո': 'n', 'ԛ': 'q', 'г': 'r', 'ԝ': 'w', 'ԁ': 'd', 'ո': 'u',
}


def check_homograph(hostname: str) -> list[str]:
    """Detect Unicode homograph attacks and suspicious character substitutions."""
    findings = []
    has_mixed_scripts = False
    replaced = []

    for ch in hostname:
        if ch in HOMOGRAPH_MAP:
            has_mixed_scripts = True
            replaced.append(f"'{ch}' (lookalike for '{HOMOGRAPH_MAP[ch]}')")

    if has_mixed_scripts:
        findings.append(f"Unicode homograph attack detected: contains deceptive characters: {', '.join(replaced[:5])}")

    if any(ord(ch) > 127 for ch in hostname):
        findings.append("Hostname contains non-ASCII internationalized characters")

    return findings


def check_punycode(hostname: str) -> list[str]:
    """Check for Punycode encoding in domain names."""
    findings = []
    if hostname.startswith('xn--') or '.xn--' in hostname:
        findings.append("Internationalized domain encoded as punycode; inspect carefully")
        try:
            decoded = idna.decode(hostname)
            findings.append(f"Punycode decodes to: {decoded}")
        except Exception:
            pass
    return findings


def check_lookalike(hostname: str) -> list[str]:
    """Detect typosquatting or brand impersonation in domain names."""
    findings = []
    parts = hostname.lower().split('.')
    if len(parts) >= 2:
        domain_name = parts[-2]
    else:
        domain_name = hostname.lower()

    # Normalize leetspeak
    normalized = (domain_name.replace('0', 'o')
                             .replace('1', 'l')
                             .replace('3', 'e')
                             .replace('5', 's')
                             .replace('@', 'a'))

    tokens = set(re.split(r'[-.]', hostname.lower()))

    for brand, legit in POPULAR_BRANDS.items():
        if len(brand) < 3:
            continue
        # Brand in tokens or domain part
        if (brand in tokens or (len(brand) >= 4 and brand in domain_name)) and not hostname.endswith('.' + legit) and hostname != legit:
            findings.append(f"Potential brand impersonation / typosquatting: domain contains brand name '{brand}', legitimate domain is '{legit}'")
        elif normalized == brand and domain_name != brand:
            findings.append(f"Lookalike / leetspeak domain impersonating brand '{brand}' ('{domain_name}' -> '{normalized}')")

    return findings


def check_misleading_subdomains(hostname: str) -> list[str]:
    """Detect brand names buried in subdomains (e.g. paypal.com.login-verify.xyz)."""
    findings = []
    parts = hostname.lower().split('.')
    if len(parts) >= 3:
        for brand in POPULAR_BRANDS:
            # If brand is in subdomain but not main domain
            subdomains = parts[:-2]
            main_domain = parts[-2] + '.' + parts[-1]
            if any(brand in sub for sub in subdomains) and brand not in main_domain:
                findings.append(f"Misleading subdomain: '{brand}' appears in subdomain while actual destination domain is '{main_domain}'")
    return findings


def check_ssl_certificate(hostname: str, port: int = 443) -> dict[str, Any]:
    """Inspect SSL/TLS certificate validity and issuer."""
    context = ssl.create_default_context()
    context.check_hostname = True
    context.verify_mode = ssl.CERT_REQUIRED

    try:
        with socket.create_connection((hostname, port), timeout=4) as sock:
            with context.wrap_socket(sock, server_hostname=hostname) as ssock:
                cert = ssock.getpeercert()
                cipher = ssock.cipher()
                version = ssock.version()

                # Parse validity
                not_after_str = cert.get('notAfter')
                expires = None
                is_expired = False
                if not_after_str:
                    try:
                        expires = datetime.datetime.strptime(not_after_str, '%b %d %H:%M:%S %Y %Z').replace(tzinfo=datetime.timezone.utc)
                        is_expired = expires < datetime.datetime.now(datetime.timezone.utc)
                    except Exception:
                        pass

                # Parse subject & issuer
                subject_dict = dict(x[0] for x in cert.get('subject', ()))
                issuer_dict = dict(x[0] for x in cert.get('issuer', ()))
                is_self_signed = subject_dict == issuer_dict

                findings = []
                if is_expired:
                    findings.append(f"SSL certificate expired on {expires}")
                if is_self_signed:
                    findings.append("SSL certificate is self-signed (untrusted issuer)")

                return {
                    'checked': True,
                    'valid': not is_expired and not is_self_signed,
                    'subject': subject_dict.get('commonName', 'Unknown'),
                    'issuer': issuer_dict.get('organizationName', issuer_dict.get('commonName', 'Unknown')),
                    'version': version,
                    'cipher': cipher[0] if cipher else 'Unknown',
                    'expires': str(expires),
                    'is_expired': is_expired,
                    'is_self_signed': is_self_signed,
                    'findings': findings
                }
    except ssl.SSLCertVerificationError as exc:
        return {'checked': True, 'valid': False, 'findings': [f"SSL certificate verification failed: {exc.verify_message}"]}
    except Exception as exc:
        # Offline or unreachable; not a positive security warning
        return {'checked': False, 'valid': None, 'error': f"Host unreachable / offline ({exc})", 'findings': []}


def trace_redirects(url: str, max_hops: int = 5) -> dict[str, Any]:
    """Trace HTTP redirect chain without executing JavaScript or downloading bodies."""
    chain = [url]
    current = url
    findings = []

    try:
        with httpx.Client(follow_redirects=False, timeout=4.0, headers={'User-Agent': 'VoidAgent-Security/1.0'}) as client:
            for _ in range(max_hops):
                try:
                    resp = client.head(current)
                except httpx.HTTPError:
                    break
                if resp.is_redirect:
                    target = resp.headers.get('location')
                    if not target:
                        break
                    # Handle relative redirect
                    from urllib.parse import urljoin
                    target = urljoin(current, target)
                    chain.append(target)
                    current = target
                else:
                    break

        if len(chain) > 1:
            initial_host = urlparse(chain[0]).hostname
            final_host = urlparse(chain[-1]).hostname
            if initial_host != final_host:
                findings.append(f"URL redirects across domains: from {initial_host} to {final_host} ({len(chain)-1} hops)")
            if len(chain) >= 4:
                findings.append(f"Excessive redirect chain detected ({len(chain)-1} hops)")

        return {'chain': chain, 'hops': len(chain) - 1, 'final_url': current, 'findings': findings}
    except Exception as exc:
        return {'chain': chain, 'hops': len(chain) - 1, 'final_url': current, 'findings': [f"Redirect trace error: {exc}"]}


def query_urlhaus(url: str) -> dict[str, Any]:
    """Query URLhaus public threat intelligence for malicious URL status."""
    try:
        with httpx.Client(timeout=3.0) as client:
            response = client.post('https://urlhaus-api.abuse.ch/v1/url/', data={'url': url})
            if response.status_code == 200:
                data = response.json()
                status = data.get('query_status')
                if status == 'ok':
                    threat = data.get('threat', 'malware')
                    reporter = data.get('reporter')
                    tags = data.get('tags', [])
                    return {
                        'checked': True,
                        'malicious': True,
                        'threat': threat,
                        'tags': tags,
                        'reporter': reporter,
                        'message': f"URLhaus flagged malicious URL: {threat} ({', '.join(tags or [])})"
                    }
                elif status == 'no_results':
                    return {'checked': True, 'malicious': False, 'message': 'No malicious records in URLhaus database'}
        return {'checked': False, 'malicious': False, 'message': 'URLhaus query returned no response'}
    except Exception as exc:
        return {'checked': False, 'malicious': False, 'message': f'URLhaus lookup unavailable ({exc})'}


def inspect_url_comprehensive(value: str, live_network: bool = False) -> dict[str, Any]:
    """Comprehensive static and heuristic analysis of a URL. Live network lookups are opt-in."""
    raw = value.strip()
    parsed = urlsplit(raw)
    findings = []
    threat_intel = {'checked': False}
    ssl_info = {'checked': False}
    redirect_info = {'hops': 0, 'chain': [raw]}

    if parsed.scheme.lower() not in {'https', 'http'} or not parsed.hostname:
        findings.append('Not a normal HTTP(S) web link; do not open automatically')
        return {
            'url': raw,
            'host': parsed.hostname,
            'scheme': parsed.scheme,
            'findings': findings,
            'assessment': 'Needs review',
            'opened': False,
            'uploaded': False
        }

    host = parsed.hostname.lower()

    if parsed.scheme == 'http':
        findings.append('Uses unencrypted HTTP')

    if parsed.username or parsed.password:
        findings.append('URL contains a deceptive user-info section')

    # Homographs & Punycode
    findings.extend(check_homograph(host))
    findings.extend(check_punycode(host))

    # Lookalikes & Brand Spoofing
    findings.extend(check_lookalike(host))

    # Misleading subdomains
    findings.extend(check_misleading_subdomains(host))

    # Shorteners
    if host in KNOWN_SHORTENERS:
        findings.append(f"Uses URL shortening service ({host}); hides actual destination")

    # Numeric host / Direct IP
    clean_host = host.replace('.', '')
    if clean_host.isdigit():
        findings.append('Link uses a numeric host instead of a domain')

    if len(host.split('.')) < 2:
        findings.append('Host is not a normal public domain')

    if len(raw) > 500:
        findings.append('Unusually long URL')

    # Path & Query Phishing Heuristics (suspicious account verification traps)
    path_lower = parsed.path.lower()
    query_lower = parsed.query.lower()
    if any(token in path_lower or token in query_lower for token in [
        'verify-account', 'banking-login', 'secure-update', 'confirm-identity',
        'update-password', 'wallet-restore', 'webscr'
    ]):
        findings.append('URL path or query parameters contain sensitive credential verification keywords')

    # Live network checks (SSL, redirects, threat intel) if explicitly requested
    if live_network:
        # SSL Inspection (if HTTPS)
        if parsed.scheme == 'https':
            port = parsed.port or 443
            ssl_info = check_ssl_certificate(host, port)
            findings.extend(ssl_info.get('findings', []))

        # Redirect Trace
        redirect_info = trace_redirects(raw)
        for rf in redirect_info.get('findings', []):
            if not rf.startswith("Redirect trace error:"):
                findings.append(rf)

        # URLhaus Threat Intel Check
        threat_intel = query_urlhaus(raw)
        if threat_intel.get('malicious'):
            findings.append(f"Confirmed Threat: {threat_intel.get('message')}")

    # Structured assessment
    if threat_intel.get('malicious'):
        assessment = "Confirmed threat detection"
    elif findings:
        assessment = "Needs review"
    else:
        assessment = "No listed warning signs found; safety is unknown"

    return {
        'url': raw,
        'host': parsed.hostname,
        'scheme': parsed.scheme,
        'port': parsed.port,
        'path': parsed.path,
        'ssl': ssl_info,
        'redirects': redirect_info,
        'threat_intel': threat_intel,
        'findings': findings,
        'assessment': assessment,
        'opened': False,
        'uploaded': False
    }
