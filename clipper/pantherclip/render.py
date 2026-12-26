"""Montage final : coupes, recadrage, zooms, sous-titres, accroche, logo, son."""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
import wave
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from . import config, lexicon
from .captions import CaptionPainter, blend, hook_sprite, pages, premultiplied, style_of
from .media import SR, Info, MediaError, ffmpeg, read_audio, read_frames
from .reframe import Reframer, Scene
from .transcribe import tidy

LEAD, TAIL = 0.12, 0.20  # marge autour des paroles, en secondes : on entre sur la voix et on sort dès la chute
MIN_RUN = 0.45  # un morceau plus court entre deux coupes se voit comme un défaut


def clip_words(transcript: dict, clip: dict) -> list[dict]:
    """Mots du clip avec les corrections de l'utilisateur ; `off` = retiré du montage."""
    edits = clip.get("edits", {})
    kws, emo = set(clip.get("keywords", [])), {int(k): v for k, v in clip.get("emojis", {}).items()}
    out = []
    for i in range(clip["i0"], clip["i1"] + 1):
        w = transcript["words"][i]
        ed = edits.get(str(i), {})
        filler = lexicon.norm(w["w"]) in lexicon.FILLERS
        out.append({"i": i, "w": ed.get("w", w["w"]), "s": w["s"], "e": w["e"], "kw": ed.get("kw", i in kws),
                    "emoji": ed.get("emoji", emo.get(i)),
                    "off": ed.get("off", bool(filler and clip["settings"]["remove_fillers"]))})
    return out


class Timeline:
    """Correspondance entre la vidéo source et le clip monté, calée sur la grille d'images."""

    def __init__(self, words: list[dict], settings: dict, env: np.ndarray, info: Info, teaser: list | None = None, env_step: float = 0.05,
                 near: tuple[float, float] = (0.0, 1e9)):
        """`near` : fin du mot qui précède le clip et début de celui qui le suit, à ne pas laisser entendre."""
        kept = [k for k, w in enumerate(words) if not w["off"]]
        if not kept:
            raise MediaError("Tous les mots du clip sont supprimés.")
        self.fps = info.rate
        # Calé sur la grille d'images de la vidéo entière : les analyses se réutilisent d'un découpage à l'autre.
        self.first = int(max(0.0, words[0]["s"] - LEAD, min(near[0], words[0]["s"] - 0.03)) * self.fps)
        self.start = self.first / self.fps
        end = min(info.duration, words[-1]["e"] + TAIL, max(near[1] - 0.02, words[-1]["e"] + 0.05))
        self.count = max(1, int(round((end - self.start) * self.fps)))
        mask = np.ones(self.count, bool)
        voiced = [env[int(w["s"] / env_step):int(w["e"] / env_step) + 1] for w in words]
        loud = float(np.median(np.concatenate(voiced))) if any(len(v) for v in voiced) else 0.0

        # Un blanc plus long que `pause` est réduit à ces deux marges.
        pause, after, before = (0.22, 0.07, 0.06) if settings.get("pace") == "rapide" else (0.45, 0.14, 0.10)

        def cut(s: float, e: float):
            a, b = max(0, round((s - self.start) * self.fps)), max(0, round((e - self.start) * self.fps))
            if b > a:
                mask[a:b] = False
            return a, b

        first, last = kept[0], kept[-1]
        if first > 0:
            cut(self.start, words[first]["s"] - 0.04)
        if last < len(words) - 1:
            cut(words[last]["e"] + 0.04, end + 1)
        blanks = []
        for p, q in zip(kept, kept[1:]):
            s, e = words[p]["e"], words[q]["s"]
            if q - p > 1:
                cut(s + 0.04, e - 0.04)
            elif settings["remove_pauses"] and e - s > pause:
                gap = env[int(s / env_step) + 1:int(e / env_step)]
                # Un blanc bruyant (rire, applaudissements, action) est conservé.
                if not len(gap) or float(gap.mean()) < 0.45 * loud:
                    blanks.append(cut(s + after, e - before))
        self._merge(mask, blanks)
        if not mask.any():
            mask[0] = True
        self.mask = mask
        self.lead = self._lead(teaser) if settings.get("cold_open") and teaser else np.zeros(0, int)
        self.src = np.concatenate([self.lead, np.nonzero(mask)[0]])
        self.duration = len(self.src) / self.fps
        self._out = (len(self.lead) + np.concatenate([[0], np.cumsum(mask)])) / self.fps
        self.words = [{**w, "s": self.at(w["s"]), "e": max(self.at(w["e"]), self.at(w["s"]) + 0.04)} for w in words if not w["off"]]
        if len(self.lead):
            self.words[0]["cut"] = True  # les sous-titres ne s'enchaînent pas par-dessus la reprise
            spans = [(w, (w["s"] - self.start) * self.fps, (w["e"] - self.start) * self.fps) for w in words if not w["off"]]
            opening = [{**w, "lead": True, "s": float(np.searchsorted(self.lead, a)) / self.fps, "e": float(np.searchsorted(self.lead, b)) / self.fps}
                       for w, a, b in spans if self.lead[0] <= (a + b) / 2 <= self.lead[-1]]
            self.words = [w for w in opening if w["e"] > w["s"]] + self.words

    def _merge(self, mask: np.ndarray, blanks: list[tuple[int, int]]):
        """Rend le blanc voisin aux morceaux trop courts, qui passeraient à l'écran comme un raté."""
        least = round(MIN_RUN * self.fps)
        while True:
            edges = np.nonzero(np.diff(np.concatenate([[False], mask, [False]]).astype(int)))[0].reshape(-1, 2)
            for a, b in edges:
                around = [x for x in blanks if x[1] == a or x[0] == b]
                if b - a < least and around:
                    x = min(around, key=lambda x: x[1] - x[0])
                    mask[x[0]:x[1]] = True
                    blanks.remove(x)
                    break
            else:
                return

    def _lead(self, teaser: list) -> np.ndarray:
        """Images du moment fort jouées en ouverture ; vide s'il est déjà au début du clip ou hors du clip."""
        a, b = (int(round((t - self.start) * self.fps)) for t in teaser)
        a, b = max(0, a), min(self.count, b)
        frames = a + np.nonzero(self.mask[a:b])[0] if b > a else np.zeros(0, int)
        if len(frames) < 0.6 * self.fps or self.mask[:a].sum() < 1.5 * self.fps:
            return np.zeros(0, int)
        return frames

    def at(self, t: float) -> float:
        """Temps source -> temps dans le clip."""
        return float(self._out[int(np.clip(round((t - self.start) * self.fps), 0, self.count))])

    def runs(self) -> list[tuple[int, int]]:
        """Suites d'images consécutives de la source, dans l'ordre du montage."""
        return [(int(r[0]), int(r[-1]) + 1) for r in np.split(self.src, np.nonzero(np.diff(self.src) != 1)[0] + 1)]


def translated(words: list[dict], translation: dict) -> list[dict]:
    """Remplace les mots prononcés par la traduction, étalée sur la durée de chaque phrase montée."""
    kws, emo = set(translation.get("keywords", [])), dict(translation.get("emojis", {}))
    out, covered = [], set()
    for line in translation["lines"]:
        size = line["i1"] - line["i0"] + 1
        covered.update(range(line["i0"], line["i1"] + 1))
        tokens = tidy([(" " + t, 0, 0) for t in re.split(r"[ \t\r\n]+", line["text"]) if t])
        for lead in (True, False):
            said = [w for w in words if line["i0"] <= w["i"] <= line["i1"] and bool(w.get("lead")) == lead]
            shown = tokens
            if lead and said:  # l'ouverture prend souvent la phrase en cours : même portion de la traduction
                a, b = ((said[0]["i"] - line["i0"]) / size, (said[-1]["i"] + 1 - line["i0"]) / size)
                shown = tokens[int(round(a * len(tokens))):int(round(b * len(tokens)))]
            elif len(said) * 2 < size:  # phrase surtout coupée au montage
                continue
            if not said or not shown:
                continue
            s, e = said[0]["s"], said[-1]["e"]
            ends = np.cumsum([len(t["w"]) + 1.5 for t in shown])
            for n, t in enumerate(shown):
                key = lexicon.norm(t["w"])
                out.append({"i": -1, "w": t["w"], "s": s + (e - s) * float(ends[n - 1] / ends[-1] if n else 0), "e": s + (e - s) * float(ends[n] / ends[-1]),
                            "kw": key in kws, "emoji": emo.get(key), "cut": n == 0})
    return sorted(out + [w for w in words if w["i"] not in covered], key=lambda w: w["s"])


def make_timeline(transcript: dict, clip: dict, env: np.ndarray, info: Info) -> Timeline:
    words, a, b = transcript["words"], clip["i0"], clip["i1"]
    near = (words[a - 1]["e"] if a else 0.0, words[b + 1]["s"] if b + 1 < len(words) else 1e9)
    return Timeline(clip_words(transcript, clip), clip["settings"], env, info, clip.get("teaser"), near=near)


class Composer:
    def __init__(self, info: Info, clip: dict, transcript: dict, env: np.ndarray, vision: dict | None, genre: str = "auto",
                 timeline: Timeline | None = None):
        self.info, self.clip, self.st = info, clip, clip["settings"]
        self.W, self.H = config.ASPECTS[self.st["aspect"]]
        self.tl = timeline or make_timeline(transcript, clip, env, info)
        vision = vision or {"shots": [{"a": 0, "b": self.tl.count, "faces": []}]}
        self.scenes = Reframer(info.width, info.height, self.W, self.H, info.rate).plan(
            vision, self.st["layout"], self.st["crop_x"], genre)
        self.scene_of = np.zeros(self.tl.count, int)
        for n, s in enumerate(self.scenes):
            self.scene_of[s.a:s.b] = n
        self.style = style_of(self.st)
        said = self.tl.words
        if clip.get("translation") and self.st.get("translate", True):
            said = translated(said, clip["translation"])
        self.pages = pages(said, self.style) if self.st["captions"] else []
        self.painter = CaptionPainter(self.style, self.W, self.H)
        self.hook = hook_sprite(clip.get("hook", ""), self.st["hook_style"], self.W, self.H) if self.st["hook_on"] else None
        self.hook_y = self._hook_y()
        self.logo = self._logo() if self.st["logo"] else None
        self.zoom = self._zoom_track()

    def _hook_y(self) -> float:
        """Haut du titre, en fraction de l'image : celui de la mise en page la plus présente pendant son affichage, pour qu'il ne saute pas."""
        usual = 0.115 if self.H > self.W else 0.05
        shown = self.tl.src[:max(1, int((self.st["hook_seconds"] or self.tl.duration) * self.info.rate))]
        places = [usual if s.hook_y is None else s.hook_y for s in self.scenes]
        return Counter(places[n] for n in self.scene_of[shown]).most_common(1)[0][0]

    def _logo(self):
        p = config.logo_path()
        if not p:
            return None
        im = Image.open(p).convert("RGBA")
        k = min(self.W, self.H) / 1080
        im.thumbnail((round(190 * k), round(120 * k)), Image.LANCZOS)
        pos, m = config.load_settings()["logo_position"], round(48 * k)
        x = m if "gauche" in pos else self.W - im.width - m
        y = round(self.H * 0.05) if "haut" in pos else self.H - im.height - round(self.H * 0.05)
        return premultiplied(im), x, y

    def _zoom_track(self) -> np.ndarray:
        """Zoom par image du clip : un cran à chaque nouvelle phrase, net sur une coupe, adouci sinon.

        Une phrase longue ne laisse pas l'image figée : le cran suivant tombe alors sur une respiration."""
        n = len(self.tl.src)
        z = np.ones(n)
        if not self.st["auto_zoom"]:
            return z
        jumps = set((np.nonzero(np.diff(self.tl.src) != 1)[0] + 1).tolist())
        jumps |= set((np.nonzero(np.diff(self.scene_of[self.tl.src]))[0] + 1).tolist())
        fps, marks, prev = self.info.rate, [], None
        for w in self.tl.words:
            if prev is None or prev["w"].rstrip("\u00a0 ")[-1:] in ".!?…":
                marks.append(int(w["s"] * fps))
            prev = w
        levels, last, level = [(0, 0)], 0, 0
        short, long = (1.5, 3.5) if self.st.get("pace") == "rapide" else (2.4, 5.5)
        breaths = [(int(b["s"] * fps), b["s"] - a["e"] + 0.3 * (a["w"].rstrip("\u00a0 ")[-1:] in ",;:"))
                   for a, b in zip(self.tl.words, self.tl.words[1:])]
        for m in sorted(set(marks) | jumps | {n}):
            while m - last > long * fps:
                rest = [x for x in breaths if last + (short + 0.6) * fps <= x[0] <= min(last + long * fps, m - short * fps)]
                if not rest:
                    break
                last, level = max(rest, key=lambda x: x[1])[0], 1 - level
                levels.append((last, level))
            if m < n and m - last >= short * fps:
                level = 1 - level
                levels.append((m, level))
                last = m
        ease = max(2, int(0.28 * fps))
        for (a, lv), nxt in zip(levels, levels[1:] + [(n, 0)]):
            b = nxt[0]
            t = np.arange(max(0, b - a)) / fps
            z[a:b] = 1 + 0.12 * lv + 0.006 * t  # légère poussée continue
            if a and a not in jumps:
                m = min(ease, b - a)
                p = np.linspace(0, 1, m)
                z[a:a + m] = z[a - 1] + (z[a:a + m] - z[a - 1]) * (p * p * (3 - 2 * p))
        return z

    # ---- une image

    def frame(self, k: int, src: np.ndarray, still: bool = False) -> np.ndarray:
        n = int(self.tl.src[k])
        t = k / self.info.rate
        scene: Scene = self.scenes[self.scene_of[n]]
        out = self._background(src) if scene.blur else np.zeros((self.H, self.W, 3), np.uint8)
        for p in scene.panels:
            self._paint(out, src, p, min(n - scene.a, len(p.cx) - 1), self.zoom[k] if p.zoomable else 1.0)
        if len(scene.panels) > 1:
            for p in scene.panels[1:]:
                x, y, w, h = p.dst
                if y:
                    out[y - 2:y + 2, x:x + w] = 12
                if x:
                    out[y:y + h, x - 2:x + 2] = 12
        after = k - len(self.tl.lead)
        if len(self.tl.lead) and 0 <= after < 4:  # éclair bref : on comprend que le clip repart du début
            out = cv2.addWeighted(out, 1, np.full_like(out, 255), (0.5, 0.35, 0.2, 0.08)[after], 0)
        self._captions(out, t, scene, still)
        if self.hook is not None:
            self._hook(out, t)
        if self.logo:
            blend(out, *self.logo)
        return out

    def _background(self, src):
        s = min(src.shape[1] / self.W, src.shape[0] / self.H)
        w, h = int(self.W * s), int(self.H * s)
        x, y = (src.shape[1] - w) // 2, (src.shape[0] - h) // 2
        small = cv2.resize(src[y:y + h, x:x + w], (self.W // 20, self.H // 20), interpolation=cv2.INTER_AREA)
        small = cv2.GaussianBlur(small, (0, 0), 2.2)
        return cv2.convertScaleAbs(cv2.resize(small, (self.W, self.H), interpolation=cv2.INTER_CUBIC), alpha=0.55)

    @staticmethod
    def _paint(out, src, p, i, zoom):
        x, y, w, h = p.dst
        cw, ch = p.cw / zoom, p.ch / zoom
        cx, cy = float(p.cx[i]), float(p.cy[i])
        if zoom > 1:  # le point fixe du zoom est au tiers haut, là où se trouve le visage
            cy -= (p.ch - ch) * 0.10
        s = w / cw
        # warpAffine accepte un cadrage au sous-pixel : pas de tremblement pendant le suivi.
        m = np.float32([[s, 0, -(cx - cw / 2) * s + (s - 1) / 2], [0, h / ch, -(cy - ch / 2) * h / ch + (h / ch - 1) / 2]])
        flag = cv2.INTER_AREA if s < 0.6 else cv2.INTER_LINEAR if s < 1 else cv2.INTER_CUBIC
        if s < 0.6:
            x0, y0 = int(max(0, cx - cw / 2)), int(max(0, cy - ch / 2))
            out[y:y + h, x:x + w] = cv2.resize(src[y0:y0 + max(1, int(ch)), x0:x0 + max(1, int(cw))], (w, h), interpolation=flag)
        else:
            out[y:y + h, x:x + w] = cv2.warpAffine(src, m, (w, h), flags=flag, borderMode=cv2.BORDER_REPLICATE)

    def _captions(self, out, t, scene, still=False):
        page = next((i for i, p in enumerate(self.pages) if p["s"] <= t < p["e"]), None)
        if page is None:
            return
        pg = self.pages[page]
        active = max((i for i, w in enumerate(pg["words"]) if w["s"] <= t + 1e-6), default=0)
        sp = self.painter.sprite(page, pg, active, self.st["emojis"])
        scale, opacity = 1.0, 1.0
        if self.style["anim"] == "pop" and not still:
            u = min(1.0, (t - pg["s"]) / 0.16)
            scale = 0.80 + 0.26 * u if u < 0.75 else 0.995 + 0.02 * (1 - u)
            opacity = min(1.0, 0.4 + u * 1.6)
        if scale < 0.99:
            sp = cv2.resize(sp, None, fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR)
        rel = self.st["caption_y"] if self.st["caption_y"] is not None else scene.caption_y
        y = int(np.clip(rel * self.H - sp.shape[0] / 2, 0, max(0, self.H - sp.shape[0])))
        blend(out, sp, (self.W - sp.shape[1]) // 2, y, opacity)

    def _hook(self, out, t):
        dur = self.st["hook_seconds"] or self.tl.duration
        if t >= dur:
            return
        u, v = min(1.0, t / 0.25), min(1.0, (dur - t) / 0.2)
        # L'accroche est visible dès la première image : elle sert aussi de miniature.
        y = round(self.H * self.hook_y - (1 - u) ** 2 * 26)
        blend(out, self.hook, 0, y, max(0.0, v))


def preview(path, info: Info, clip: dict, transcript: dict, env, vision, genre: str, t: float) -> np.ndarray:
    """Une image exacte du rendu à l'instant `t` du clip."""
    c = Composer(info, clip, transcript, env, vision, genre)
    k = int(np.clip(round(t * info.rate), 0, len(c.tl.src) - 1))
    src = next(read_frames(path, info, c.tl.start + c.tl.src[k] / info.rate, 1, info.width, info.height))
    return c.frame(k, src, still=True)


def source_frames(path, info: Info, tl: Timeline):
    """Images de la source dans l'ordre du montage : l'ouverture, puis le clip."""
    passes = [(0, tl.count, tl.mask)]
    if len(tl.lead):
        a, b = int(tl.lead[0]), int(tl.lead[-1]) + 1
        passes.insert(0, (a, b - a, tl.mask[a:b]))
    for first, count, mask in passes:
        for n, src in enumerate(read_frames(path, info, tl.start + first / info.rate, count, info.width, info.height)):
            if mask[n]:
                yield src


def cut_audio(path, tl: Timeline) -> np.ndarray:
    """Son du clip monté ; courts fondus à chaque coupe pour éviter les clics."""
    audio = read_audio(path, tl.start, tl.count / tl.fps)
    need = int(np.ceil(tl.count / tl.fps * SR)) + 1
    if len(audio) < need:
        audio = np.concatenate([audio, np.zeros((need - len(audio), 2), np.float32)])
    parts, fade = [], int(0.008 * SR)
    for a, b in tl.runs():
        seg = audio[round(a / tl.fps * SR):round(b / tl.fps * SR)].copy()
        f = min(fade, len(seg) // 2)
        if f:
            ramp = np.linspace(0, 1, f, dtype=np.float32)[:, None]
            seg[:f] *= ramp
            seg[-f:] *= ramp[::-1]
        parts.append(seg)
    return np.concatenate(parts)


def render(path, info: Info, clip: dict, transcript: dict, env, vision, genre: str, dest: Path, on_progress=lambda p: None) -> dict:
    """Écrit le MP4 et sa miniature ; renvoie durée et mises en page utilisées."""
    c = Composer(info, clip, transcript, env, vision, genre)
    tl, total = c.tl, len(c.tl.src)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.stem + ".partiel.mp4")
    with tempfile.TemporaryDirectory() as td:
        wav, args = Path(td) / "a.wav", []
        if info.has_audio:
            pcm = (np.clip(cut_audio(path, tl), -1, 1) * 32767).astype("<i2")
            with wave.open(str(wav), "wb") as w:
                w.setnchannels(2)
                w.setsampwidth(2)
                w.setframerate(SR)
                w.writeframes(pcm.tobytes())
            args = ["-i", str(wav)]
        log = open(Path(td) / "log.txt", "w+b")
        cmd = [ffmpeg(), "-v", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{c.W}x{c.H}", "-r", info.fps,
               "-i", "pipe:0", *args, "-map", "0:v", *(["-map", "1:a", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", str(SR),
                                                        "-c:a", "aac", "-b:a", "192k"] if args else []),
               "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
               "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-movflags", "+faststart",
               "-t", f"{tl.duration:.4f}", str(tmp)]
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log)
        frames = source_frames(path, info, tl)
        k, thumb = 0, None
        try:
            workers = min(6, os.cpu_count() or 2)
            with ThreadPoolExecutor(workers) as pool:
                queue: deque = deque()
                for j, src in enumerate(frames):
                    queue.append(pool.submit(c.frame, j, src))
                    while len(queue) > workers * 2 or (queue and j == total - 1):
                        img = queue.popleft().result()
                        if k == min(total - 1, int(0.7 * info.rate)):
                            thumb = img
                        p.stdin.write(img.data)
                        k += 1
                        if k % 15 == 0:
                            on_progress(k / total)
            p.stdin.close()
        except BrokenPipeError:
            pass
        except BaseException:  # montage annulé : sans cela, ffmpeg attendrait la suite indéfiniment
            p.kill()
            p.wait()
            log.close()
            tmp.unlink(missing_ok=True)
            raise
        finally:
            frames.close()
        code = p.wait()
        if code:
            log.seek(0)
            tmp.unlink(missing_ok=True)
            raise MediaError(f"Échec de l'encodage : {log.read().decode(errors='replace')[-300:]}")
        log.close()
    tmp.replace(dest)
    if thumb is not None:
        t = cv2.resize(thumb, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        dest.with_suffix(".jpg").write_bytes(cv2.imencode(".jpg", t, [cv2.IMWRITE_JPEG_QUALITY, 86])[1].tobytes())
    return {"duration": round(tl.duration, 2), "layouts": sorted({s.layout for s in c.scenes})}
