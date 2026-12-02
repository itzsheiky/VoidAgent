import re


def direct_action(prompt):
    text = prompt.strip().rstrip('.!').casefold()

    # Video search & playback
    match = re.fullmatch(r'(?:please )?(?:search (?:for )?and )?open (?:the )?first (?:actual )?video (?:for|about|on) (.+?)(?: please)?', text)
    if match:
        return 'browser_first_video', {'query': match[1]}
    match = re.fullmatch(r'(?:please )?(?:play(?: a| the)? video (?:for|about|on)?|search (?:for )?and play video (?:for|about|on)?|youtube (?:search )?for )(.+?)(?: please)?', text)
    if match:
        return 'browser_first_video', {'query': match[1]}

    # Protection & Security
    match = re.fullmatch(r'(?:please )?(?:run )?defender scan (?:on )?(?:file )?(.+?)(?: please)?', prompt.strip(), re.I)
    if match:
        return 'protection_defender_scan', {'path': match[1].strip(' "'), 'allow_cloud': False}
    match = re.fullmatch(r'(?:please )?(?:scan|check|inspect) (?:the )?(?:downloaded )?file (.+?)(?: for malware)?(?: please)?', prompt.strip(), re.I)
    if match:
        return 'protection_inspect_file', {'path': match[1].strip(' "')}
    match = re.fullmatch(r'(?:please )?(?:scan|decode|check|analyze) (?:the |this )?qr(?: code)?(?: (?:in|at|from) (.+?))?(?: please)?', prompt.strip(), re.I)
    if match:
        target_path = (match[1] or 'qr.png').strip(' "')
        return 'protection_decode_qr', {'path': target_path}
    match = re.fullmatch(r'(?:please )?(?:is this website safe\??|check|inspect) (?:the )?(?:link|url|website)? ?(https?://\S+)(?: please)?', prompt.strip(), re.I)
    if match:
        return 'protection_check_url', {'url': match[1]}

    # Scam & Email Analysis
    match = re.fullmatch(r'(?:please )?(?:check whether this email is a scam|analyze (?:this )?scam|check scam):?\s*(.+)', prompt.strip(), re.I)
    if match:
        return 'protection_analyze_scam', {'text': match[1]}

    # System & Network Security Voice/NL Shortcuts
    if text in {"check my firewall", "check firewall", "check defender", "system security health", "security health", "check security health"}:
        return "protection_system_health", {}
    if text in {"show suspicious network connections", "show network connections", "check network connections", "network monitor", "network security"}:
        return "protection_network_status", {}
    if text in {"generate a security report", "generate security report", "export security report", "show security report"}:
        return "protection_security_report", {"format": "markdown"}

    match = re.fullmatch(r'(?:please )?(?:scan (?:this |the )?python project for vulnerabilities|scan project for vulnerabilities|audit code security)(?: in (.+?))?', text)
    if match:
        return 'protection_code_audit', {'path': match[1].strip(' "') if match[1] else '.'}

    # System & Hardware Information
    if text in {"system resources", "system information", "monitor system", "show system resources", "system info"}:
        return "system_information", {}
    if text in {"detect installed games", "list installed games", "show games", "list games"}:
        return "games_discover", {}
    if text in {"list applications", "list installed apps", "find installed applications", "list apps"}:
        return "apps_discover", {}

    # Coding repository status
    if text in {"git status", "repository status", "repo status", "check git status", "workspace status"}:
        return "coding_repo_status", {}

    # Close applications
    match = re.fullmatch(
        r"(?:please )?(?:close|exit|terminate|kill)(?: the)? (?:window |application |app )?"
        r"(calculator|notepad|edge|chrome|visual studio code|vscode|spotify|steam|discord|paint|cmd|terminal)"
        r"(?: window)?(?: please)?",
        text,
    )
    if match:
        target = match[1]
        if target in ("vscode", "visual studio code"):
            target = "Visual Studio Code"
        elif target == "notepad":
            target = "Notepad"
        elif target == "calculator":
            target = "Calculator"
        return "desktop_close_application", {"title": target}

    # Open / Launch applications
    match = re.fullmatch(
        r"(?:please )?(?:open|launch) (calculator|notepad|edge|chrome|visual studio code|vscode|"
        r"spotify|steam|discord|genshin(?: impact)?|hoyoplay|paint|explorer|file explorer)"
        r"(?: (?:and )?verify (?:its |the )?window)?(?: for me)?(?: please)?",
        text,
    )
    if match:
        raw_name = match[1]
        if raw_name == 'genshin':
            name = 'Genshin Impact'
        elif raw_name in ('vscode', 'visual studio code'):
            name = 'visual studio code'
        elif raw_name in ('file explorer', 'explorer'):
            name = 'explorer'
        else:
            name = raw_name
        return "apps_launch", {"name": name}

    # Browser Web Search
    match = re.fullmatch(r"(?:please )?(?:search (?:the )?web for|google|web search for) (.+?)(?: please)?", text)
    if match:
        return "browser_search", {"query": match[1]}

    # Calculator
    match = re.fullmatch(r"(?:calculate|compute) ([\d\s.+*/()%×−-]+)", text)
    if match:
        return "calculator_evaluate", {"expression": match[1].replace("×", "*").replace("−", "-")}

    # Media controls
    media = {
        "pause video": "pause", "play video": "play", "resume video": "resume",
        "mute video": "mute", "unmute video": "unmute", "video status": "status",
        "pause music": "pause", "resume music": "resume", "mute music": "mute",
        "unmute music": "unmute", "what is playing": "status", "increase volume": "volume_up",
        "decrease volume": "volume_down", "next song": "next",
    }
    if text in media:
        return "music_control", {"action": media[text]}

    return None
