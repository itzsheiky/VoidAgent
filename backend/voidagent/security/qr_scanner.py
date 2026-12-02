"""QR code decoding and security analysis: UPI scams, phishing URLs, Wi-Fi, and multiple QRs."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import cv2
from PIL import Image

from voidagent.security.url_scanner import inspect_url_comprehensive


def parse_upi(qr_text: str) -> dict[str, Any] | None:
    """Parse and inspect UPI payment QR codes (upi://pay?pa=...)."""
    if not qr_text.lower().startswith('upi://pay'):
        return None

    parsed = urlsplit(qr_text)
    params = parse_qs(parsed.query)

    vpa = params.get('pa', [''])[0]
    name = params.get('pn', [''])[0]
    amount = params.get('am', [''])[0]
    currency = params.get('cu', ['INR'])[0]
    note = params.get('tn', [''])[0]
    mc = params.get('mc', [''])[0]  # Merchant code

    findings = []
    # Key UPI scam indicator
    findings.append("CRITICAL WARNING: Entering your UPI PIN sends money. PIN is NEVER required to receive money or refunds.")

    if not amount:
        findings.append("Dynamic amount: QR does not specify an amount, allowing the sender/terminal to request any balance.")
    else:
        try:
            val = float(amount)
            if val > 10000:
                findings.append(f"High transaction amount requested: {currency} {val:,.2f}")
        except ValueError:
            pass

    # Check deceptive naming in payee vs handle
    if name:
        lower_name = name.lower()
        if any(w in lower_name for w in ['refund', 'support', 'customercare', 'cashback', 'prize', 'lottery']):
            findings.append(f"High scam risk: Payee name claims to be '{name}' (often used in customer support / cashback fraud)")

    if not vpa or '@' not in vpa:
        findings.append("Malformed or suspicious payee UPI address (VPA)")

    return {
        'is_upi': True,
        'payee_vpa': vpa,
        'payee_name': name,
        'amount': amount or 'Unspecified (User enters amount)',
        'currency': currency,
        'note': note,
        'merchant_code': mc,
        'findings': findings,
        'recommended_action': 'Verify the recipient name and VPA before proceeding in your official banking app. Never enter your PIN to claim money.'
    }


def parse_wifi(qr_text: str) -> dict[str, Any] | None:
    """Parse and inspect Wi-Fi connection QR codes (WIFI:S:...;T:...;P:...;)."""
    if not qr_text.upper().startswith('WIFI:'):
        return None

    raw = qr_text[5:]
    fields = {}
    for part in raw.split(';'):
        if ':' in part:
            k, v = part.split(':', 1)
            fields[k.upper()] = v

    ssid = fields.get('S', 'Unknown')
    auth_type = fields.get('T', 'WPA').upper()
    password = fields.get('P', '')
    hidden = fields.get('H', 'false').lower() == 'true'

    findings = []
    if auth_type in {'NOPASS', '', 'NONE'}:
        findings.append("Insecure Wi-Fi: network has no password / encryption")
    elif auth_type == 'WEP':
        findings.append("Weak encryption: WEP is deprecated and easily compromised")

    return {
        'is_wifi': True,
        'ssid': ssid,
        'auth_type': auth_type,
        'password': '●' * len(password) if password else 'None',
        'hidden': hidden,
        'findings': findings,
        'recommended_action': 'Do not connect automatically to unfamiliar Wi-Fi networks in public places.'
    }


def decode_qr_comprehensive(path: Path) -> dict[str, Any]:
    """Decode single or multiple QR codes from an image and analyze safety."""
    path = path.resolve()
    if not path.is_file():
        raise ValueError(f"File not found: {path}")

    # Check image size limit (20 MP)
    with Image.open(path) as probe:
        if probe.width * probe.height > 25_000_000:
            raise ValueError("QR image exceeds 25 megapixel limit")

    image = cv2.imread(str(path))
    if image is None:
        raise ValueError("Cannot read QR image (unsupported format or corrupt)")

    detector = cv2.QRCodeDetector()
    decoded_items = []

    # Try multi-detection first
    try:
        ok, decoded_info, _, _ = detector.detectAndDecodeMulti(image)
        if ok and decoded_info:
            for text in decoded_info:
                if text and text.strip():
                    decoded_items.append(text.strip())
    except Exception:
        pass

    # If multi didn't find anything, try single decode
    if not decoded_items:
        text, _, _ = detector.detectAndDecode(image)
        if text and text.strip():
            decoded_items.append(text.strip())

    # Preprocessing fallback (border + upscale)
    if not decoded_items:
        bordered = cv2.copyMakeBorder(image, 24, 24, 24, 24, cv2.BORDER_CONSTANT, value=(255, 255, 255))
        enlarged = cv2.resize(bordered, None, fx=3, fy=3, interpolation=cv2.INTER_NEAREST)
        text, _, _ = detector.detectAndDecode(enlarged)
        if text and text.strip():
            decoded_items.append(text.strip())

    # Contrast threshold fallback
    if not decoded_items:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        thresh = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 51, 10)
        text, _, _ = detector.detectAndDecode(thresh)
        if text and text.strip():
            decoded_items.append(text.strip())

    if not decoded_items:
        return {
            'decoded': False,
            'qr_count': 0,
            'items': [],
            'opened': False,
            'connected': False,
            'assessment': 'No QR code could be decoded from this image'
        }

    results = []
    all_findings = []

    for text in decoded_items:
        upi_info = parse_upi(text)
        wifi_info = parse_wifi(text)
        url_info = None

        if upi_info:
            kind = 'UPI Payment Request'
            all_findings.extend(upi_info.get('findings', []))
        elif wifi_info:
            kind = 'Wi-Fi Network Configuration'
            all_findings.extend(wifi_info.get('findings', []))
        elif text.lower().startswith(('http://', 'https://')):
            kind = 'Web URL'
            url_info = inspect_url_comprehensive(text)
            all_findings.extend(url_info.get('findings', []))
        else:
            kind = 'Plain Text / Custom Scheme'

        results.append({
            'kind': kind,
            'text': text[:2048],
            'upi': upi_info,
            'wifi': wifi_info,
            'url_analysis': url_info,
        })

    assessment = "Suspicious indicators" if all_findings else "Decoded successfully; safety cannot be guaranteed"

    # Backward compatibility with existing single-link tests
    legacy_links = [r['url_analysis'] for r in results if r.get('url_analysis')]

    return {
        'decoded': True,
        'qr_count': len(results),
        'text': results[0]['text'] if results else '',
        'primary_kind': results[0]['kind'] if results else 'None',
        'items': results,
        'links': legacy_links,
        'findings': all_findings,
        'assessment': assessment,
        'opened': False,
        'connected': False,
        'paid': False
    }
