"""Chemins et réglages persistants (tout reste sur la machine de l'utilisateur)."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

PKG = Path(__file__).resolve().parent
ASSETS = PKG / "assets"
FONTS = ASSETS / "fonts"
EMOJI = ASSETS / "emoji"
STATIC = PKG / "static"
FACE_MODEL = ASSETS / "face_detection_yunet_2023mar.onnx"

DATA = Path(os.environ.get("PANTHER_CLIP_DATA", PKG.parent / "data")).resolve()
PROJECTS = DATA / "projects"
SETTINGS_FILE = DATA / "settings.json"

ASPECTS = {"9:16": (1080, 1920), "1:1": (1080, 1080), "4:5": (1080, 1350), "16:9": (1920, 1080)}

# Réglages appliqués à chaque nouveau clip, modifiables clip par clip dans l'éditeur.
CLIP_DEFAULTS = {
    "aspect": "9:16",
    "layout": "auto",
    "crop_x": None,  # None = suivi automatique, sinon 0..1
    "captions": True,
    "template": "karaoke",
    "font": None,
    "caption_size": 1.0,
    "caption_y": None,  # None = selon la mise en page, sinon 0..1
    "caption_color": None,
    "highlight_color": None,
    "max_words": None,
    "keywords": True,
    "emojis": True,
    "hook_on": True,
    "hook_style": "blanc",
    "hook_seconds": 5,  # 0 = toute la durée
    "remove_pauses": True,
    "remove_fillers": True,
    "auto_zoom": True,
    "logo": True,
    "pace": "normal",
    "cold_open": False,  # ouvrir sur le moment le plus fort, puis dérouler le clip
    "translate": True,  # sans effet tant qu'aucune traduction n'a été demandée
}

SETTINGS_DEFAULTS = {
    "anthropic_api_key": "",
    "model": "claude-opus-5-6",
    "whisper_model": "auto",
    "cookies_browser": "",
    "logo_position": "haut-droite",
    "clip": dict(CLIP_DEFAULTS),
}

_lock = threading.Lock()


def load_settings() -> dict:
    merged = json.loads(json.dumps(SETTINGS_DEFAULTS))
    try:
        saved = json.loads(SETTINGS_FILE.read_text("utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return merged
    clip = saved.pop("clip", {})
    merged.update({k: v for k, v in saved.items() if k in merged})
    merged["clip"].update({k: v for k, v in clip.items() if k in CLIP_DEFAULTS})
    return merged


def save_settings(changes: dict) -> dict:
    with _lock:
        current = load_settings()
        clip = changes.pop("clip", None) or {}
        current.update({k: v for k, v in changes.items() if k in SETTINGS_DEFAULTS})
        current["clip"].update({k: v for k, v in clip.items() if k in CLIP_DEFAULTS})
        write_json(SETTINGS_FILE, current, private=True)
        return current


def logo_path() -> Path | None:
    p = DATA / "logo.png"
    return p if p.exists() else None


def write_json(path: Path, data, private: bool = False) -> None:
    """Écriture atomique : un arrêt brutal ne laisse jamais un fichier à moitié écrit."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600 if private else 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)
