"""Email and message scam analyzer: phishing, fake jobs, crypto, bank urgency, and social engineering."""
from __future__ import annotations

import email
import re
from email import policy
from pathlib import Path
from typing import Any

SCAM_PATTERNS = [
    {
        'category': 'Fake Job / Employment Scam',
        'keywords': ['data entry', 'telegram interview', 'work from home', 'daily payout', 'part time job',
                     'pay registration fee', 'equipment deposit', 'salary $500/day', 'salary $300/day',
                     'task based earning', 'hr manager on whatsapp'],
        'description': 'Typical employment fraud indicators: upfront fee for equipment, interview on unverified Telegram/WhatsApp, or unrealistic daily compensation.'
    },
    {
        'category': 'Investment / Cryptocurrency Fraud',
        'keywords': ['double your bitcoin', 'guaranteed returns', 'risk-free profit', 'crypto trading bot',
                     'send btc', 'send eth', '100% daily profit', 'investment opportunity', 'binary options'],
        'description': 'Typical cryptocurrency or investment scam indicators: promises of guaranteed profits, risk-free returns, or sending funds to receive doubled amounts.'
    },
    {
        'category': 'Fake Bank / KYC Suspension Urgency',
        'keywords': ['account suspended', 'account will be suspended', 'kyc expired', 'expired kyc',
                     'kyc verification', 'pan card update', 'update your pan', 'update pan',
                     'verify your identity within 24 hours', 'verify your identity',
                     'account will be blocked', 'unauthorized transaction alert', 'click here to restore access',
                     'debit card blocked', 'bank account suspended'],
        'description': 'Artificial urgency claiming account suspension or expired KYC to rush the victim into clicking a phishing link.'
    },
    {
        'category': 'UPI / Payment Receipt Scam',
        'keywords': ['enter upi pin to receive', 'scan qr to get money', 'cashback credited', 'receive refund',
                     'pin is required to credit', 'payment pending enter pin'],
        'description': 'Payment fraud: fraudsters claim entering your PIN will credit money, but UPI PINs are exclusively used to AUTHORIZE DEBITS.'
    },
    {
        'category': 'Tech Support / Remote Access Scam',
        'keywords': ['microsoft tech support', 'windows virus alert', 'computer infected call toll free',
                     'download anydesk', 'install teamviewer', 'quickassist', 'call 1-800', 'trojan detected on pc'],
        'description': 'Tech support fraud: fake virus warnings instructing the victim to call an unknown number and install remote access software.'
    },
    {
        'category': 'One-Time Password (OTP) Theft',
        'keywords': ['share the otp', 'provide the 6-digit code', 'verification code sent to your phone',
                     'tell me the code to cancel', 'otp for refund'],
        'description': 'Credential / OTP harvesting: banks and legitimate companies never ask users to share SMS or authenticator OTP codes.'
    },
    {
        'category': 'CEO / Executive Impersonation (BEC)',
        'keywords': ['are you at your desk', 'in a confidential meeting', 'buy apple gift cards',
                     'purchase google play cards', 'urgent wire transfer', 'do not call me text only'],
        'description': 'Business Email Compromise (BEC): impersonation of leadership requesting gift cards or urgent wire transfers while claiming to be unavailable by phone.'
    },
    {
        'category': 'Legal / Authority Intimidation Extortion',
        'keywords': ['arrest warrant', 'police notice', 'customs seized parcel', 'narcotics department',
                     'court subpoena', 'federal bureau', 'legal action', 'avoid legal action',
                     'legal action within 2 hours', 'cyber crime department'],
        'description': 'Authority intimidation: impersonating law enforcement, customs, or court officials with threats of immediate arrest to induce panic payments.'
    },
    {
        'category': 'Fake Delivery Notification',
        'keywords': ['package held at warehouse', 'incomplete delivery address', 'pay $1.50 customs fee',
                     'usps delivery attempt failed', 'dhl parcel tracking click here', 'fedex redelivery fee'],
        'description': 'Smishing / phishing delivery lures: claiming a package cannot be delivered to collect credit card details on fake postal landing pages.'
    },
    {
        'category': 'Lottery / Prize / Grant Fraud',
        'keywords': ['you have won', 'congratulations lottery', 'unclaimed funds', 'united nations grant',
                     'claim your prize', 'beneficiary of', 'inheritance fund'],
        'description': 'Advance fee fraud: claiming you won a lottery or grant you never entered, followed by requests for "processing fees".'
    }
]


def extract_eml_data(content: bytes | str) -> dict[str, Any]:
    """Parse .eml email file headers and body."""
    if isinstance(content, str):
        content = content.encode('utf-8')
    try:
        msg = email.message_from_bytes(content, policy=policy.default)
        headers = {
            'from': str(msg.get('From', '')),
            'to': str(msg.get('To', '')),
            'subject': str(msg.get('Subject', '')),
            'reply_to': str(msg.get('Reply-To', '')),
            'return_path': str(msg.get('Return-Path', '')),
            'date': str(msg.get('Date', '')),
            'authentication_results': str(msg.get('Authentication-Results', '')),
        }
        body = ""
        if msg.is_multipart():
            for part in msg.walk():
                ctype = part.get_content_type()
                if ctype in {'text/plain', 'text/html'}:
                    try:
                        body += part.get_content() + "\n"
                    except Exception:
                        pass
        else:
            try:
                body = msg.get_content()
            except Exception:
                body = str(msg.get_payload())
        return {'headers': headers, 'body': body}
    except Exception as exc:
        return {'headers': {}, 'body': str(content), 'error': str(exc)}


def analyze_scam_content(text: str, eml_path: Path | None = None) -> dict[str, Any]:
    """Analyze email or message text for social engineering, urgency, and fraud tactics."""
    eml_info = None
    if eml_path and eml_path.is_file():
        try:
            eml_info = extract_eml_data(eml_path.read_bytes())
            text = (eml_info.get('headers', {}).get('subject', '') + "\n" +
                    eml_info.get('body', '') + "\n" + text)
        except Exception:
            pass

    lower = text.lower()
    flagged_categories = []
    matched_phrases = []
    urgency_score = 0

    # Test patterns
    for pattern in SCAM_PATTERNS:
        hits = [kw for kw in pattern['keywords'] if kw in lower]
        if hits:
            flagged_categories.append({
                'category': pattern['category'],
                'matched_keywords': hits,
                'explanation': pattern['description']
            })
            matched_phrases.extend(hits)

    # Urgency indicators
    urgency_words = ['urgent', 'immediately', 'within 24 hours', 'within 1 hour', 'today only',
                     'account suspended', 'warrant', 'act now', 'expires soon', 'do not delay']
    found_urgency = [w for w in urgency_words if w in lower]
    urgency_score = min(100, len(found_urgency) * 25)

    # Check for suspicious links inside message
    urls = re.findall(r'https?://[^\s<>"]+|www\.[^\s<>"]+', text)

    # Header spoofing check (if .eml provided)
    header_warnings = []
    if eml_info and eml_info.get('headers'):
        h = eml_info['headers']
        f = h.get('from', '').lower()
        rp = h.get('return_path', '').lower()
        rt = h.get('reply_to', '').lower()
        if rt and f and rt not in f and f not in rt:
            header_warnings.append(f"Reply-To address ({rt}) does not match From address ({f})")
        if rp and f and rp not in f and f not in rp:
            header_warnings.append(f"Return-Path header ({rp}) differs from sender From header ({f})")
        auth = h.get('authentication_results', '').lower()
        if 'spf=fail' in auth:
            header_warnings.append("SPF authentication failed: sender IP is not authorized by the domain's SPF record")
        if 'dkim=fail' in auth:
            header_warnings.append("DKIM authentication failed: cryptographic email signature is invalid")
        if 'dmarc=fail' in auth:
            header_warnings.append("DMARC alignment failed")

    # Risk Calculation
    risk_score = 0
    if flagged_categories:
        risk_score += len(flagged_categories) * 30
    if urgency_score > 0:
        risk_score += urgency_score // 3
    if header_warnings:
        risk_score += len(header_warnings) * 20
    if urls and flagged_categories:
        risk_score += 20

    risk_score = min(100, risk_score)

    if risk_score >= 60:
        verdict = "High Likelihood of Fraud / Social Engineering"
    elif risk_score >= 30:
        verdict = "Suspicious Indicators Detected"
    else:
        verdict = "Low Risk Indicators Found"

    precautions = [
        "Never share passwords, PINs, or SMS OTP codes with anyone.",
        "Verify urgent claims by contacting the institution directly via their official phone number or website.",
        "Do not click links or download attachments in unexpected emails or messages.",
        "Remember: Receiving money via UPI or bank transfer never requires entering a secret PIN."
    ]

    return {
        'verdict': verdict,
        'risk_score': risk_score,
        'urgency_score': urgency_score,
        'urgency_indicators': found_urgency,
        'flagged_categories': flagged_categories,
        'matched_phrases': list(set(matched_phrases)),
        'header_warnings': header_warnings,
        'embedded_urls': urls[:10],
        'precautions': precautions,
        'sample_preview': text[:200].strip() + ('...' if len(text) > 200 else '')
    }
