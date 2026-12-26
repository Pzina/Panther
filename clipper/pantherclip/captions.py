"""Sous-titres animés, accroche et emojis, dessinés avec Pillow puis incrustés image par image."""
from __future__ import annotations

import re
import threading
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .config import EMOJI, FONTS
from .lexicon import emoji_file
from .transcribe import restarts

FONT_FILES = {
    "Montserrat": ("Montserrat.ttf", 900), "Poppins": ("Poppins-ExtraBold.ttf", None), "Poppins doux": ("Poppins-Bold.ttf", None),
    "Anton": ("Anton-Regular.ttf", None), "Bangers": ("Bangers-Regular.ttf", None), "Bebas Neue": ("BebasNeue-Regular.ttf", None),
}

# mode : comment le mot prononcé ressort (couleur, boite, apparition, aucun)
TEMPLATES = {
    "karaoke": dict(label="Karaoké", font="Montserrat", size=78, upper=True, color="#FFFFFF", highlight="#04F827", key="#FFFD03",
                    mode="couleur", stroke=8, shadow=0.5, words=4, chars=22, lines=2, anim="pop"),
    "impact": dict(label="Impact", font="Anton", size=108, upper=True, color="#FFFFFF", highlight="#FFD400", key="#FF4B3E",
                   mode="couleur", stroke=10, shadow=0.7, words=3, chars=16, lines=1, anim="pop"),
    "surligne": dict(label="Surligné", font="Poppins", size=74, upper=False, color="#FFFFFF", highlight="#7A3CFF", key=None,
                     mode="boite", stroke=5, shadow=0.5, words=5, chars=24, lines=2, anim="aucune"),
    "podcast": dict(label="Podcast", font="Poppins doux", size=62, upper=False, color="#FFFFFF", highlight="#FFB800", key=None,
                    mode="couleur", stroke=0, shadow=0, plate="#101014", words=7, chars=26, lines=2, anim="aucune"),
    "motamot": dict(label="Mot à mot", font="Montserrat", size=116, upper=True, color="#FFFFFF", highlight="#FFFFFF", key="#FFE600",
                    mode="aucun", stroke=10, shadow=0.6, words=1, chars=14, lines=1, anim="pop"),
    "apparition": dict(label="Apparition", font="Poppins", size=80, upper=False, color="#FFFFFF", highlight="#FFFFFF", key="#3DDCFF",
                       mode="apparition", stroke=6, shadow=0.6, words=5, chars=20, lines=2, anim="aucune"),
    "bd": dict(label="BD", font="Bangers", size=106, upper=True, color="#FFE94A", highlight="#FFFFFF", key="#FF5CA8",
               mode="couleur", stroke=11, shadow=0.8, words=3, chars=16, lines=1, anim="pop", tilt=-3),
    "minimal": dict(label="Minimal", font="Poppins doux", size=54, upper=False, color="#FFFFFF", highlight="#FFFFFF", key=None,
                    mode="aucun", stroke=0, shadow=0.9, words=7, chars=32, lines=2, anim="aucune"),
}

HOOK_STYLES = {
    "blanc": dict(label="Blanc", bg="#FFFFFF", fg="#0B0B0F"), "noir": dict(label="Noir", bg="#0B0B0F", fg="#FFFFFF"),
    "jaune": dict(label="Jaune", bg="#FFE100", fg="#0B0B0F"), "rouge": dict(label="Rouge", bg="#F0263C", fg="#FFFFFF"),
    "contour": dict(label="Contour", bg=None, fg="#FFFFFF"),
}


@lru_cache(maxsize=128)
def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    file, weight = FONT_FILES[name]
    f = ImageFont.truetype(str(FONTS / file), size)
    if weight:
        f.set_variation_by_axes([weight])
    return f


@lru_cache(maxsize=256)
def emoji_image(emo: str, size: int) -> Image.Image | None:
    p = EMOJI / emoji_file(emo)
    if not p.exists():
        return None
    im = Image.open(p).convert("RGBA")
    return im.resize((round(im.width * size / im.height), size), Image.LANCZOS)


def premultiplied(im: Image.Image) -> np.ndarray:
    """RGBA Pillow -> BGRA prémultiplié, prêt pour `blend`."""
    a = np.asarray(im.convert("RGBA")).astype(np.uint16)
    out = np.empty(a.shape, np.uint8)
    for i, c in enumerate((2, 1, 0)):
        out[..., i] = (a[..., c] * a[..., 3] + 127) // 255
    out[..., 3] = a[..., 3]
    return out


def blend(frame: np.ndarray, sprite: np.ndarray, x: int, y: int, opacity: float = 1.0) -> None:
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(frame.shape[1], x + sprite.shape[1]), min(frame.shape[0], y + sprite.shape[0])
    if x1 <= x0 or y1 <= y0:
        return
    s = sprite[y0 - y:y1 - y, x0 - x:x1 - x].astype(np.uint16)
    if opacity < 1:
        s = (s * int(opacity * 256)) >> 8
    roi = frame[y0:y1, x0:x1]
    roi[:] = np.minimum(255, s[..., :3] + (roi.astype(np.uint16) * (255 - s[..., 3:]) + 127) // 255)


def style_of(settings: dict) -> dict:
    st = dict(TEMPLATES.get(settings.get("template"), TEMPLATES["karaoke"]))
    if settings.get("font") in FONT_FILES:
        st["font"] = settings["font"]
    st["size"] = st["size"] * float(settings.get("caption_size") or 1)
    if settings.get("caption_color"):
        st["color"] = settings["caption_color"]
    if settings.get("highlight_color"):
        st["highlight"] = settings["highlight_color"]
    if settings.get("max_words"):
        st["words"] = int(settings["max_words"])
        st["chars"] = max(st["chars"], 14)
    if not settings.get("keywords", True):
        st["key"] = None
    return st


def display(word: str, style: dict) -> str:
    w = re.sub(r"[.,;:…]+$", "", word.strip()).strip("«»\"“”\u00a0 ")
    return w.upper() if style["upper"] else w


def pages(words: list[dict], style: dict) -> list[dict]:
    """Groupes de mots affichés ensemble. Chaque mot : {w, s, e, kw, emoji} en temps de sortie."""
    out, cur = [], []

    def flush():
        if cur:
            out.append({"words": list(cur), "s": cur[0]["s"], "e": cur[-1]["e"]})
            cur.clear()

    for w in words:
        if not display(w["w"], style):
            continue
        if cur:
            length = sum(len(x["w"]) + 1 for x in cur) + len(w["w"])
            if (w.get("cut") or len(cur) >= style["words"] or length > style["chars"] * style["lines"] or w["s"] - cur[-1]["e"] > 0.55
                    or len(cur) > 1 and restarts(cur[-1]["w"], w["w"])
                    or re.search(r"[.!?…]$" if len(cur) < 2 else r"[.!?…,;:]$", cur[-1]["w"].replace("\u00a0", ""))):
                flush()
        cur.append(w)
    flush()
    for a, b in zip(out, out[1:]):
        # Tient jusqu'au groupe suivant si l'intervalle est court, sinon s'efface peu après le dernier mot.
        a["e"] = b["s"] if b["s"] - a["e"] < 0.5 else a["e"] + 0.25
    if out:
        out[-1]["e"] += 0.4
    return out


class CaptionPainter:
    """Dessine un groupe de mots ; met en cache une image par mot actif."""

    def __init__(self, style: dict, out_w: int, out_h: int):
        self.st, self.W = style, out_w
        self.k = min(out_w, out_h) / 1080
        self.cache: dict = {}
        self.lock = threading.Lock()  # le rendu compose plusieurs images à la fois

    def sprite(self, page_id: int, page: dict, active: int, emojis: bool) -> np.ndarray:
        key = (page_id, active if self.st["mode"] != "aucun" else 0)
        with self.lock:
            if key not in self.cache:
                if len(self.cache) > 64:
                    self.cache.clear()
                self.cache[key] = premultiplied(self._draw(page, active, emojis))
            return self.cache[key]

    def _layout(self, texts: list[str], size: int):
        f = font(self.st["font"], size)
        space = f.getlength(" ") * 1.05 + (size * 0.16 if self.st["mode"] == "boite" else 0)
        limit = self.W * 0.86
        widths = [f.getlength(t) for t in texts]
        total = sum(widths) + space * (len(texts) - 1)

        def wrap(target: float):
            lines, x = [[]], 0.0
            for i, w in enumerate(widths):
                if lines[-1] and x + w > target:
                    lines.append([])
                    x = 0.0
                lines[-1].append((i, x, w))
                x += w + space
            return lines

        lines = wrap(limit)
        if len(lines) == 2:  # deux lignes équilibrées plutôt qu'une pleine et un mot orphelin
            for share in (0.52, 0.58, 0.65, 0.75):
                even = wrap(max(total * share, max(widths)))
                if len(even) == 2:
                    lines = even
                    break
        return f, lines

    def _draw(self, page: dict, active: int, emojis: bool) -> Image.Image:
        st, k = self.st, self.k
        texts = [display(w["w"], st) for w in page["words"]]
        size = max(12, round(st["size"] * k))
        f, lines = self._layout(texts, size)
        while size > 14 and (len(lines) > max(2, st["lines"]) or max(l[-1][1] + l[-1][2] for l in lines) > self.W * 0.9):
            size = int(size * 0.93)
            f, lines = self._layout(texts, size)
        stroke, pad = round(st["stroke"] * k), round(46 * k)
        lh = round(size * 1.22)
        emo = next((w["emoji"] for w in page["words"] if w.get("emoji")), None) if emojis else None
        emo_im = emoji_image(emo, round(size * 1.45)) if emo else None
        top = pad + (emo_im.height + round(10 * k) if emo_im else 0)
        height = top + lh * len(lines) + pad
        im = Image.new("RGBA", (self.W, height), (0, 0, 0, 0))
        widths = [l[-1][1] + l[-1][2] for l in lines]
        if st.get("plate"):
            m = round(26 * k)
            wmax = max(widths)
            ImageDraw.Draw(im).rounded_rectangle(
                ((self.W - wmax) / 2 - m, top - m * 0.5, (self.W + wmax) / 2 + m, top + lh * len(lines) + m * 0.5), round(24 * k), st["plate"] + "D9")
        placed = [(i, (self.W - widths[r]) / 2 + x, top + r * lh + lh / 2, w) for r, line in enumerate(lines) for i, x, w in line]
        visible = [p for p in placed if st["mode"] != "apparition" or p[0] <= active]
        if st["shadow"]:
            sh = Image.new("L", im.size, 0)
            d = ImageDraw.Draw(sh)
            for i, x, y, _ in visible:
                d.text((x, y + 5 * k), texts[i], font=f, fill=int(255 * st["shadow"]), anchor="lm", stroke_width=stroke)
            sh = sh.filter(ImageFilter.GaussianBlur(9 * k))
            im.paste((0, 0, 0, 255), (0, 0), sh)
        d = ImageDraw.Draw(im)
        if stroke:  # tous les contours d'abord, pour qu'aucun ne recouvre la lettre voisine
            for i, x, y, _ in visible:
                d.text((x, y), texts[i], font=f, fill="#000000", anchor="lm", stroke_width=stroke, stroke_fill="#000000")
        for i, x, y, w in visible:
            word, color = page["words"][i], st["color"]
            if st["key"] and word.get("kw"):
                color = st["key"]
            if i == active and st["mode"] == "couleur":
                color = st["highlight"]
            if i == active and st["mode"] == "boite":
                mx = size * 0.15
                d.rounded_rectangle((x - mx, y - lh * 0.49, x + w + mx, y + lh * 0.49), round(16 * k), st["highlight"])
            d.text((x, y), texts[i], font=f, fill=color, anchor="lm")
        if emo_im:
            im.alpha_composite(emo_im, ((self.W - emo_im.width) // 2, pad))
        if st.get("tilt"):
            im = im.rotate(st["tilt"], Image.BICUBIC, expand=False)
        # Rembourrage symétrique : le milieu de l'image correspond au milieu du texte.
        extra = top - pad
        if extra:
            full = Image.new("RGBA", (self.W, height + extra), (0, 0, 0, 0))
            full.paste(im, (0, 0))
            im = full
        return im


def hook_sprite(text: str, style_name: str, out_w: int, out_h: int) -> np.ndarray | None:
    """Titre d'accroche : une boîte par ligne, texte centré."""
    text = re.sub(r"\s+([€%?!:;»])", "\u00a0\\1", text.strip())
    text = re.sub(r"[ \t\r\n]+", " ", text)
    if not text:
        return None
    st = HOOK_STYLES.get(style_name, HOOK_STYLES["blanc"])
    k = min(out_w, out_h) / 1080
    size = round(62 * k)
    while True:
        f = font("Poppins", size)
        lines = [""]
        for w in text.split(" "):
            trial = f"{lines[-1]} {w}".strip()
            if lines[-1] and f.getlength(trial) > min(out_w, out_h) * 0.78:
                lines.append(w)
            else:
                lines[-1] = trial
        if len(lines) <= 3 or size < 24 * k:
            break
        size = int(size * 0.92)
    lh, mx = round(size * 1.42), round(size * 0.45)
    im = Image.new("RGBA", (out_w, lh * len(lines) + round(40 * k)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    top = round(20 * k)
    if st["bg"]:
        for n, line in enumerate(lines):
            w = f.getlength(line)
            d.rounded_rectangle(((out_w - w) / 2 - mx, top + n * lh - 1, (out_w + w) / 2 + mx, top + (n + 1) * lh + 1), round(18 * k), st["bg"])
    for n, line in enumerate(lines):
        y = top + n * lh + lh / 2
        d.text((out_w / 2, y), line, font=f, fill=st["fg"], anchor="mm", stroke_width=0 if st["bg"] else round(7 * k), stroke_fill="#000000")
    return premultiplied(im)
