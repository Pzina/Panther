"""Recadrage : choisit une mise en page par plan et calcule le mouvement de caméra."""
from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np

from .vision import is_corner, same_place, speaker

BRIEF = 0.7  # secondes : plus court, un plan est une transition ou un flash, pas une nouvelle mise en page
LAYOUTS = ("auto", "fill", "fit", "split", "three", "four", "screen", "gameplay")


@dataclass
class Panel:
    dst: tuple[int, int, int, int]  # x, y, largeur, hauteur dans l'image finale
    cx: np.ndarray  # centre du cadrage, une valeur par image du passage (pixels source)
    cy: np.ndarray
    cw: float  # taille du cadrage (pixels source)
    ch: float
    zoomable: bool = False


@dataclass
class Scene:
    a: int
    b: int
    layout: str
    panels: list[Panel] = field(default_factory=list)
    caption_y: float = 0.70
    blur: bool = False  # fond flouté derrière une image entière
    hook_y: float | None = None  # haut du titre d'accroche, None = place habituelle


def _smooth(ns: list, vals: list, a: int, b: int, still: float, fps: float) -> np.ndarray:
    """Trajectoire d'un visage : cadre fixe s'il bouge peu, suivi doux sinon."""
    grid = np.arange(a, b)
    v = np.interp(grid, ns, vals)
    if len(ns) < 3 or np.percentile(vals, 95) - np.percentile(vals, 5) < still:
        return np.full(len(grid), float(np.median(vals)))
    sigma = max(1.0, 0.55 * fps)
    r = int(3 * sigma)
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    return np.convolve(np.pad(v, r, "edge"), k / k.sum(), "valid")


class Reframer:
    def __init__(self, src_w: int, src_h: int, out_w: int, out_h: int, fps: float):
        self.sw, self.sh, self.W, self.H, self.fps = src_w, src_h, out_w, out_h, fps

    def _panel(self, dst, face: dict | None, a: int, b: int, face_share: float, eye: float = 0.42,
               max_w: float | None = None, min_scale: float = 0.45, x: float | None = None,
               box: tuple[float, float, float, float] | None = None) -> Panel:
        """Cadre un visage pour qu'il occupe `face_share` de la hauteur du panneau, sans sortir de `box` (pixels source)."""
        aspect = dst[2] / dst[3]
        x0, y0, x1, y1 = box or (0, 0, self.sw, self.sh)
        full = min(y1 - y0, (x1 - x0) / aspect)  # plus grand cadre possible
        ch = full
        if face is not None:
            ch = min(full, max(full * min_scale, face["h"] * self.sh / face_share))
        if max_w:
            ch = max(full * 0.25, min(ch, max_w / aspect))
        cw = ch * aspect
        n = b - a
        if face is None:
            cx, cy = np.full(n, self.sw / 2.0), np.full(n, self.sh / 2.0)
        else:
            cx = _smooth(face["n"], [v * self.sw for v in face["x"]], a, b, 0.16 * cw, self.fps)
            cy = _smooth(face["n"], [v * self.sh for v in face["y"]], a, b, 0.20 * ch, self.fps) + (0.5 - eye) * ch
        if x is not None:
            cx = np.full(n, cw / 2 + x * (self.sw - cw))
        return Panel(dst, np.clip(cx, x0 + cw / 2, x1 - cw / 2), np.clip(cy, y0 + ch / 2, y1 - ch / 2), cw, ch)

    # ---- mises en page

    def fill(self, a, b, face, x=None) -> Scene:
        p = self._panel((0, 0, self.W, self.H), face, a, b, 0.20, 0.40, min_scale=0.62, x=x)
        p.zoomable = True
        return Scene(a, b, "fill", [p], 0.70)

    def group(self, a, b, faces) -> Scene | None:
        """Plusieurs visages qui tiennent ensemble dans un seul cadre plein écran."""
        cw = min(self.sw, self.sh * self.W / self.H)
        left = min(np.min(f["x"]) - f["w"] * 0.65 for f in faces) * self.sw
        right = max(np.max(f["x"]) + f["w"] * 0.65 for f in faces) * self.sw
        if right - left > cw:
            return None
        ch = cw * self.H / self.W
        n = b - a
        cx = float(np.clip((left + right) / 2, cw / 2, self.sw - cw / 2))
        return Scene(a, b, "fill", [Panel((0, 0, self.W, self.H), np.full(n, cx), np.full(n, self.sh / 2.0), cw, ch, True)], 0.70)

    def fit(self, a, b) -> Scene:
        h = min(self.H, round(self.W * self.sh / self.sw / 2) * 2)
        w = min(self.W, round(h * self.sw / self.sh / 2) * 2)
        n = b - a
        p = Panel(((self.W - w) // 2, (self.H - h) // 2, w, h), np.full(n, self.sw / 2.0), np.full(n, self.sh / 2.0), self.sw, self.sh)
        y = (self.H + h) / 2 / self.H + 0.07
        return Scene(a, b, "fit", [p], y if y < 0.85 else 0.74, blur=True)

    def grid(self, a, b, faces, name) -> Scene:
        W, H = self.W, self.H
        if name == "split":
            cells = [(0, 0, W, H // 2), (0, H // 2, W, H - H // 2)] if H >= W else [(0, 0, W // 2, H), (W // 2, 0, W - W // 2, H)]
            y = 0.5 if H >= W else 0.78
        elif name == "three":
            h = H // 3
            cells, y = [(0, i * h, W, h if i < 2 else H - 2 * h) for i in range(3)], 2 / 3
        else:
            w, h = W // 2, H // 2
            cells, y = [(0, 0, w, h), (w, 0, W - w, h), (0, h, w, H - h), (w, h, W - w, H - h)], 0.5
        xs = [float(np.median(f["x"])) * self.sw for f in faces]
        panels = []
        for i, (cell, f) in enumerate(zip(cells, faces)):
            near = min((abs(xs[i] - x) for j, x in enumerate(xs) if j != i), default=self.sw)
            # Le cadre s'arrête avant le visage du voisin.
            room = 2 * max(f["w"] * self.sw * 0.9, near - f["w"] * self.sw * 0.6)
            panels.append(self._panel(cell, f, a, b, 0.42, 0.45, max_w=room, min_scale=0.3))
        return Scene(a, b, name, panels, y)

    def _inset(self, face: dict, cam: dict | None) -> tuple[float, float, float, float] | None:
        """Cadre de la webcam dans ce plan, en pixels ; suit un zoom ajouté au montage de la vidéo d'origine."""
        if not cam or not cam.get("inset"):
            return None
        x0, y0, x1, y1 = cam["inset"]
        k = face["h"] / cam["h"]
        if abs(k - 1) > 0.12:
            fx, fy = float(np.median(face["x"])), float(np.median(face["y"]))
            x0, x1 = (fx + (v - cam["x"]) * k for v in (x0, x1))
            y0, y1 = (fy + (v - cam["y"]) * k for v in (y0, y1))
        return max(0.0, x0) * self.sw, max(0.0, y0) * self.sh, min(1.0, x1) * self.sw, min(1.0, y1) * self.sh

    def content_and_face(self, a, b, face, name, cam=None) -> Scene:
        """Écran partagé ou jeu en cours, avec la personne dans l'autre panneau."""
        W, H = self.W, self.H
        box = self._inset(face, cam)
        if name == "gameplay":
            # Une webcam presque carrée demande un bandeau plus haut, sinon le visage serait coupé.
            top = round(H * 0.3) if not box else round(min(0.4 * H, max(0.3 * H, W * (box[3] - box[1]) / (box[2] - box[0]))))
            fdst, cdst, y = (0, 0, W, top), (0, top, W, H - top), top / H + 0.06
        else:
            top = round(min(H * 0.5, W * 3 / 4))
            cdst, fdst, y = (0, 0, W, top), (0, top, W, H - top), top / H
        n, aspect = b - a, cdst[2] / cdst[3]
        cw = min(self.sw, self.sh * aspect)
        fx = float(np.median(face["x"]))
        # Le contenu est cadré du côté opposé à la webcam, déjà visible dans l'autre panneau.
        cx = self.sw / 2 if name == "gameplay" else (self.sw - cw / 2 if fx < 0.5 else cw / 2)
        if box:  # si la place le permet, le contenu s'arrête avant la webcam
            if fx < 0.5 and box[2] + 0.015 * self.sw + cw <= self.sw:
                cx = max(cx, box[2] + 0.015 * self.sw + cw / 2)
            elif fx >= 0.5 and box[0] - 0.015 * self.sw - cw >= 0:
                cx = min(cx, box[0] - 0.015 * self.sw - cw / 2)
        content = Panel(cdst, np.full(n, cx), np.full(n, self.sh / 2.0), cw, cw / aspect)
        # Le visage est en haut dans la mise en page « jeu » : le titre passe sous les sous-titres pour ne pas le cacher.
        return Scene(a, b, name, [content, self._panel(fdst, face, a, b, 0.45, 0.46, min_scale=0.15, box=box)], y,
                     hook_y=y + 0.08 if name == "gameplay" else None)

    # ---- choix

    def _auto(self, shot: dict, genre: str) -> list[Scene]:
        a, b, faces = shot["a"], shot["b"], shot["faces"]
        if genre == "action":  # plan large de terrain : ne pas cadrer un spectateur ou un joueur au hasard
            faces = [f for f in faces if f["h"] > 0.13]
        target, source = self.W / self.H, self.sw / self.sh
        if not faces:
            return [self.fill(a, b, None) if abs(source / target - 1) < 0.25 else self.fit(a, b)]
        if target >= source * 0.95:
            return [self.fill(a, b, max(faces, key=lambda f: f["h"]))]
        if len(faces) == 1:
            f = faces[0]
            if is_corner(f) and target <= 1:
                return [self.content_and_face(a, b, f, "gameplay" if genre == "gaming" else "screen")]
            return [self.fill(a, b, f)]
        big = max(faces, key=lambda f: f["h"])
        if len(faces) == 2 and min(f["h"] for f in faces) < 0.65 * big["h"]:
            return [self.fill(a, b, big)]  # la seconde personne est en retrait
        together = self.group(a, b, faces)
        if together:
            return [together]
        if len(faces) >= 3 and target < 1:
            return [self.grid(a, b, faces[:4], "three" if len(faces) == 3 else "four")]
        # Deux personnes : partagé pendant l'échange, plein cadre pendant les longues prises de parole.
        scenes: list[Scene] = []
        for s, e, who in speaker(shot, self.fps):
            solo = e - s >= 5 * self.fps
            if not solo and scenes and scenes[-1].layout == "split":
                scenes[-1] = self.grid(scenes[-1].a, e, faces, "split")
            else:
                scenes.append(self.fill(s, e, faces[who]) if solo else self.grid(s, e, faces, "split"))
        return scenes

    def _follow(self, shots: list[dict], cam: dict | None, genre: str) -> list[Scene]:
        """Mise en page automatique, plan par plan ; la webcam garde sa place et une transition ne change rien."""
        cam = cam if self.W <= self.H else None
        out: list[list[Scene]] = []
        for s in shots:
            mine = next((f for f in s.get("corner", []) if same_place(f, cam)), None) if cam else None
            if mine:
                out.append([self.content_and_face(s["a"], s["b"], mine, "gameplay" if genre == "gaming" else "screen", cam)])
            elif s["b"] - s["a"] < BRIEF * self.fps and (cam or not s["faces"]):
                out.append([])
            else:
                out.append(self._auto(s, genre))
        for k in range(1, len(out)):  # une transition prolonge le plan d'avant...
            if not out[k] and out[k - 1]:
                out[k] = [self._held(out[k - 1][-1], shots[k], -1)]
        for k in reversed(range(len(out) - 1)):  # ... ou annonce le premier plan du clip
            if not out[k] and out[k + 1]:
                out[k] = [self._held(out[k + 1][0], shots[k], 0)]
        return [x for s, scenes in zip(shots, out) for x in (scenes or self._auto(s, genre))]

    @staticmethod
    def _held(scene: Scene, shot: dict, k: int) -> Scene:
        """Même mise en page, caméra arrêtée sur sa dernière position (k = -1) ou sa première (k = 0)."""
        a, b = shot["a"], shot["b"]
        return replace(scene, a=a, b=b, panels=[replace(p, cx=np.full(b - a, p.cx[k]), cy=np.full(b - a, p.cy[k])) for p in scene.panels])

    def _forced(self, shot: dict, layout: str, crop_x: float | None, cam: dict | None = None) -> list[Scene]:
        a, b, faces = shot["a"], shot["b"], shot["faces"]
        need = {"split": 2, "three": 3, "four": 4}.get(layout)
        if layout == "fit":
            return [self.fit(a, b)]
        if need and len(faces) >= need:
            chosen = sorted(sorted(faces, key=lambda f: -f["h"])[:need], key=lambda f: np.median(f["x"]))
            return [self.grid(a, b, chosen, layout)]
        mine = next((f for f in shot.get("corner", []) if same_place(f, cam)), None) if cam else None
        if layout in ("screen", "gameplay") and (mine or faces):
            return [self.content_and_face(a, b, mine or max(faces, key=lambda f: len(f["n"])), layout, cam if mine else None)]
        if crop_x is not None or not faces:
            return [self.fill(a, b, None, crop_x)]
        return [self.fill(s, e, faces[who]) for s, e, who in speaker(shot, self.fps)]

    def plan(self, vision: dict, layout: str = "auto", crop_x: float | None = None, genre: str = "auto") -> list[Scene]:
        if layout == "auto" and crop_x is None:
            return self._follow(vision["shots"], vision.get("cam"), genre)
        return [x for shot in vision["shots"] for x in self._forced(shot, layout, crop_x, vision.get("cam"))]
