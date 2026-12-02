import json
import threading

DEFAULTS = {"intro": True, "reduced_motion": False, "mascot": True, "minimize_to_tray": True,
            "mode": "Auto", "voice": False, "voice_mode": "push", "voice_device": None,
            "voice_sensitivity": 0.45, "voice_speech_timeout": 12, "vision_model": None,
            "coding_model": None, "mascot_size": 160, "mascot_opacity": 0.9,
            "theme": "Liquid Void", "glass_opacity": 0.19, "accent": "#a66cff",
            "animation_intensity": 0.7, "font_size": 15, "density": "Comfortable",
            "sidebar_visible": True, "hardware_acceleration": True, "always_on_top": False,
            "nickname": "Morning Star", "liquid_blur": 28, "liquid_reflection": 0.65,
            "cosmic_background": True, "background_animation": True, "telemetry_visible": True,
            "liquid_sidebar_compact": False, "downloads_monitor": False,
            "permissions": {"browser": True, "desktop": True, "files": True,
                            "terminal": True, "memory": True, "research": True, "coding": True,
                            "protection": True}}
_lock = threading.Lock()


def load(home):
    try:
        return DEFAULTS | json.loads((home / "data" / "preferences.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return dict(DEFAULTS)


def save(home, changes):
    with _lock:
        data = load(home) | changes
        target = home / "data" / "preferences.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
        temporary.replace(target)
    return data
