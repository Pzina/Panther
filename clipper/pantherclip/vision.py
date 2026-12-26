"""Analyse d'image d'un clip : changements de plan, visages, personne qui parle."""
from __future__ import annotations

import cv2
import numpy as np

from .config import FACE_MODEL
from .media import Info, read_frames

DETECT_EVERY = 3


def _mouth(gray: np.ndarray, f: np.ndarray) -> np.ndarray | None:
    """Vignette 32x24 de la bouche, normalisée en taille et en lumière."""
    x, y, w, h = f[:4]
    mx, my = (f[10] + f[12]) / 2, (f[11] + f[13]) / 2
    hw, hh = w * 0.28, h * 0.17
    x0, x1, y0, y1 = int(mx - hw), int(mx + hw), int(my - hh), int(my + hh)
    if x0 < 0 or y0 < 0 or x1 > gray.shape[1] or y1 > gray.shape[0] or x1 - x0 < 5 or y1 - y0 < 4:
        return None
    p = cv2.resize(gray[y0:y1, x0:x1], (32, 24)).astype(np.float32)
    return (p - p.mean()) / (p.std() + 8)


def _is_cut(a: np.ndarray, b: np.ndarray, ha: np.ndarray, hb: np.ndarray) -> bool:
    """Compare la composition de deux images plutôt que leur luminosité : fiable aussi en scène sombre."""
    palette = float(np.abs(ha - hb).sum()) / 2
    sa, sb = float(a.std()), float(b.std())
    if min(sa, sb) < 2:  # image unie : seule la couleur renseigne
        return palette > 0.5 or float(np.abs(a - b).mean()) > 40
    corr = float(((a - a.mean()) * (b - b.mean())).mean()) / (sa * sb)
    return corr < 0.7 and float(np.abs(a - b).mean()) > 0.25 * (sa + sb) / 2 or palette > 0.6


def analyse(path, info: Info, start: float, count: int, on_progress=lambda p: None) -> dict:
    """Coordonnées renvoyées en fractions de l'image (0..1), une entrée par image du clip."""
    w = 640 if info.width >= info.height else 400
    h = max(2, round(w * info.height / info.width / 2) * 2)
    det = cv2.FaceDetectorYN.create(str(FACE_MODEL), "", (w, h), 0.7)
    cuts, dets, prev, prev_hist = [0], [], None, None
    for n, frame in enumerate(read_frames(path, info, start, count, w, h)):
        small = cv2.resize(frame, (64, 36), interpolation=cv2.INTER_AREA)
        hist = cv2.calcHist([cv2.cvtColor(small, cv2.COLOR_BGR2HSV)], [0, 1], None, [16, 8], [0, 180, 0, 256])
        hist /= hist.sum()
        cur = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32)
        is_cut = prev is not None and n - cuts[-1] > 5 and _is_cut(prev, cur, prev_hist, hist)
        if is_cut:
            cuts.append(n)
        prev, prev_hist = cur, hist
        if n % DETECT_EVERY == 0 or is_cut:
            faces = det.detect(frame)[1]
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            row = []
            for f in (faces if faces is not None else []):
                row.append({"x": float((f[0] + f[2] / 2) / w), "y": float((f[1] + f[3] / 2) / h),
                            "w": float(f[2] / w), "h": float(f[3] / h), "m": _mouth(gray, f)})
            dets.append((n, row))
        if n % 30 == 0:
            on_progress(n / count)
    return {"count": count, "shots": [_shot(a, b, dets) for a, b in zip(cuts, cuts[1:] + [count])]}


def _shot(a: int, b: int, dets: list) -> dict:
    rows = [(n, r) for n, r in dets if a <= n < b]
    tracks: list[dict] = []
    for n, row in rows:
        free = list(range(len(tracks)))
        for f in sorted(row, key=lambda f: -f["w"]):
            best, bd = None, 1.0
            for k in free:
                last = tracks[k]["last"]
                size = max(last["w"], f["w"])
                d = float(np.hypot((f["x"] - last["x"]) / size, (f["y"] - last["y"]) / max(last["h"], f["h"])))
                if d < bd and 0.5 < f["w"] / last["w"] < 2:
                    best, bd = k, d
            if best is None:
                tracks.append({"obs": [], "last": f})
                best = len(tracks) - 1
            else:
                free.remove(best)
            old = tracks[best]["last"]
            act = float(np.abs(f["m"] - old["m"]).mean()) if f["m"] is not None and old["m"] is not None and tracks[best]["obs"] else 0.0
            tracks[best]["obs"].append((n, f["x"], f["y"], f["w"], f["h"], act))
            tracks[best]["last"] = f
    keep = []
    for t in tracks:
        o = np.array(t["obs"], np.float64)
        if len(o) >= max(1, 0.4 * len(rows)):
            keep.append({"n": o[:, 0].tolist(), "x": o[:, 1].tolist(), "y": o[:, 2].tolist(),
                         "w": float(np.median(o[:, 3])), "h": float(np.median(o[:, 4])), "act": o[:, 5].tolist()})
    if keep:
        big = max(t["h"] for t in keep)
        keep = [t for t in keep if t["h"] > 0.55 * big]  # ignore les silhouettes d'arrière-plan
        keep = sorted(sorted(keep, key=lambda t: -t["h"] * len(t["n"]))[:4], key=lambda t: np.median(t["x"]))
    return {"a": a, "b": b, "faces": keep}


def speaker(shot: dict, fps: float, min_hold: float = 1.5) -> list[tuple[int, int, int]]:
    """Découpe un plan en passages (début, fin, visage qui parle) d'après le mouvement des lèvres."""
    a, b, faces = shot["a"], shot["b"], shot["faces"]
    if len(faces) < 2:
        return [(a, b, 0)]
    grid = np.arange(a, b)
    acts = np.stack([np.interp(grid, f["n"], f["act"]) for f in faces])
    win = max(3, int(fps * 1.2))
    acts = np.stack([np.convolve(np.pad(x, win // 2, "edge"), np.ones(win) / win, "same")[win // 2: win // 2 + len(grid)] for x in acts])
    who, cur = [], int(acts.mean(axis=1).argmax())
    for k in range(len(grid)):
        best = int(acts[:, k].argmax())
        if best != cur and acts[best, k] > 1.35 * acts[cur, k]:
            cur = best
        who.append(cur)
    runs = []
    for k, x in enumerate(who):
        if runs and runs[-1][2] == x:
            runs[-1][1] = a + k + 1
        else:
            runs.append([a + k, a + k + 1, x])
    hold = min_hold * fps
    merged = [runs[0]]
    for r in runs[1:]:
        if r[1] - r[0] < hold or merged[-1][2] == r[2]:
            merged[-1][1] = r[1]
        elif merged[-1][1] - merged[-1][0] < hold and len(merged) == 1:
            merged[-1] = [merged[-1][0], r[1], r[2]]
        else:
            merged.append(r)
    return [tuple(r) for r in merged]


def crop(v: dict, offset: int, count: int) -> dict:
    """Extrait `count` images d'une analyse plus longue, à partir de l'image `offset`."""
    shots = []
    for s in v["shots"]:
        a, b = max(0, s["a"] - offset), min(count, s["b"] - offset)
        if b <= a:
            continue
        faces = []
        for f in s["faces"]:
            keep = [k for k, n in enumerate(f["n"]) if a <= n - offset < b]
            if keep:
                faces.append({**f, "n": [f["n"][k] - offset for k in keep], **{c: [f[c][k] for k in keep] for c in ("x", "y", "act")}})
        shots.append({"a": a, "b": b, "faces": faces})
    return {"count": count, "shots": shots}
