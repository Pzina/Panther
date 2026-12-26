"""Validation des réglages d'un clip, qu'ils viennent de l'interface ou des consignes."""
from __future__ import annotations

import re

from . import captions, config
from .reframe import LAYOUTS

PACES = ("normal", "rapide")
CHOICES = {"aspect": tuple(config.ASPECTS), "layout": LAYOUTS, "template": tuple(captions.TEMPLATES),
           "hook_style": tuple(captions.HOOK_STYLES), "pace": PACES}
COLORS = ("caption_color", "highlight_color")
NUMBERS = {"caption_size": (0.5, 2), "caption_y": (0.05, 0.95), "crop_x": (0, 1), "hook_seconds": (0, 600), "max_words": (1, 10)}


def clean_settings(s: dict) -> dict:
    """Ne garde que des réglages connus et dans leurs bornes."""
    out = {k: v for k, v in s.items() if k in config.CLIP_DEFAULTS}
    for k, values in CHOICES.items():
        if k in out and out[k] not in values:
            del out[k]
    if out.get("font") not in captions.FONT_FILES and "font" in out:
        out["font"] = None
    for k in COLORS:
        if out.get(k) and not re.fullmatch(r"#[0-9a-fA-F]{6}", str(out[k])):
            out[k] = None
    for k, (lo, hi) in NUMBERS.items():
        if out.get(k) is not None:
            try:
                out[k] = min(hi, max(lo, float(out[k])))
            except (TypeError, ValueError):
                del out[k]
    return out
