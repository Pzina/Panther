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
    grays, keep_every = [], max(1, count // (DETECT_EVERY * 80))  # quelques dizaines d'images, pour mesurer le cadre d'une webcam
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
            if len(dets) % keep_every == 0:
                grays.append((n, gray))
        if n % 30 == 0:
            on_progress(n / count)
    shots = [_shot(a, b, dets) for a, b in zip(cuts, cuts[1:] + [count])]
    cam = webcam(shots, count)
    if cam:
        cam["inset"] = _inset(grays, shots, cam)
        shots = [_shot(a, b, dets) for s in shots for a, b in _punches(s, cam)]
    return {"count": count, "shots": shots, "cam": cam}


def is_corner(f: dict) -> bool:
    """Petit visage immobile dans un coin de l'image : une webcam incrustée, le plus souvent."""
    x, y = float(np.median(f["x"])), float(np.median(f["y"]))
    return f["h"] < 0.24 and (x < 0.27 or x > 0.73) and (y > 0.62 or y < 0.3) and float(np.std(f["x"])) < 0.03


def same_place(f: dict, cam: dict) -> bool:
    return abs(np.median(f["x"]) - cam["x"]) < 0.045 and abs(np.median(f["y"]) - cam["y"]) < 0.06 and 0.7 < f["h"] / cam["h"] < 1.4


def webcam(shots: list[dict], count: int) -> dict | None:
    """Webcam présente au même endroit pendant une bonne partie du clip, même si un plan ou un mème la masque par moments."""
    best, top = None, 0
    for s in shots:
        for f in s["corner"]:
            cam = {"x": float(np.median(f["x"])), "y": float(np.median(f["y"])), "w": f["w"], "h": f["h"]}
            seen = [(t["b"] - t["a"], g, len(t["faces"]) == 1 and same_place(t["faces"][0], cam)) for t in shots for g in t["corner"] if same_place(g, cam)]
            total, alone = sum(d for d, _, _ in seen), sum(d for d, _, only in seen if only)
            if total > top and total >= 0.4 * count and alone >= 0.3 * count:
                n = np.repeat(np.arange(len(seen)), [d for d, _, _ in seen])  # médianes pondérées par la durée des plans
                at = lambda v: float(np.median(np.array([v(g) for _, g, _ in seen])[n]))
                top, best = total, {"x": at(lambda g: np.median(g["x"])), "y": at(lambda g: np.median(g["y"])), "w": at(lambda g: g["w"]), "h": at(lambda g: g["h"])}
    return best


def _punches(shot: dict, cam: dict) -> list[tuple[int, int]]:
    """Coupe un plan là où le montage d'origine agrandit la webcam puis la remet en place : chaque morceau a son propre cadre."""
    a, b = shot["a"], shot["b"]
    f = next((f for f in shot["corner"] if same_place(f, cam)), None)
    if not f or len(f["n"]) < 10:
        return [(a, b)]
    moved = (np.abs(np.array(f["x"]) - cam["x"]) > 0.014) & (np.abs(np.array(f["y"]) - cam["y"]) > 0.028)
    moved = np.convolve(np.pad(moved.astype(int), 2, "edge"), np.ones(5, int), "valid") >= 3  # un écart isolé n'est qu'un mouvement de tête
    marks = [a] + [int(f["n"][k]) for k in np.nonzero(np.diff(moved.astype(int)))[0] + 1] + [b]
    return [(x, y) for x, y in zip(marks, marks[1:]) if y > x]


def _inset(grays: list, shots: list[dict], cam: dict) -> list[float] | None:
    """Bords intérieurs de l'incrustation (x0, y0, x1, y1, en fractions) : seules lignes qui ne bougent jamais d'une image à l'autre."""
    spans = [(s["a"], s["b"]) for s in shots for f in s["corner"]
             if same_place(f, cam) and abs(f["h"] / cam["h"] - 1) < 0.1 and abs(np.median(f["x"]) - cam["x"]) < 0.012]
    pics = [g for n, g in grays if any(a <= n < b for a, b in spans)]
    if len(pics) < 6:
        return None
    pics = np.stack(pics).astype(np.int16)
    h, w = pics.shape[1:]
    gx, gy = np.zeros((h, w), np.float32), np.zeros((h, w), np.float32)
    gx[:, 1:-1] = np.percentile(np.abs(pics[:, :, 2:] - pics[:, :, :-2]), 35, axis=0)
    gy[1:-1] = np.percentile(np.abs(pics[:, 2:] - pics[:, :-2]), 35, axis=0)
    fx, fy, fw, fh = cam["x"] * w, cam["y"] * h, cam["w"] * w, cam["h"] * h

    def edge(grad: np.ndarray, start: float, step: int, reach: float) -> int | None:
        """Ligne la plus éloignée du visage dont presque toute la longueur est un contour permanent (à 2 px près)."""
        found, at = None, int(start)
        while 2 <= at < len(grad) - 2 and abs(at - start) < reach:
            if (grad[at - 2:at + 3].max(axis=0) > 14).mean() > 0.8:
                found = at
            at += step
        return found

    rows = slice(int(max(0, fy - 0.6 * fh)), int(min(h, fy + 0.8 * fh)))
    cols = slice(int(max(0, fx - 0.9 * fw)), int(min(w, fx + 0.9 * fw)))
    left, right = edge(gx[rows].T, fx - fw * 0.6, -1, 5 * fw), edge(gx[rows].T, fx + fw * 0.6, 1, 5 * fw)
    up, down = edge(gy[:, cols], fy - fh * 0.6, -1, 3 * fh), edge(gy[:, cols], fy + fh * 0.6, 1, 3 * fh)
    # Une webcam collée au bord n'a pas de ligne de ce côté ; vers l'intérieur de l'image, il en faut une.
    if (right if cam["x"] < 0.5 else left) is None or (down if cam["y"] < 0.5 else up) is None:
        return None
    m = 0.013 * w  # laisse dehors l'épaisseur du liseré
    box = [left + m if left is not None else 0, up + m if up is not None else 0, right - m if right is not None else w, down - m if down is not None else h]
    if box[2] - box[0] < 1.3 * fw or box[3] - box[1] < 1.1 * fh:
        return None
    return [box[0] / w, box[1] / h, box[2] / w, box[3] / h]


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
    corner = [t for t in keep if is_corner(t)]  # avant le tri : à côté d'un grand visage, une webcam passerait pour l'arrière-plan
    if keep:
        big = max(t["h"] for t in keep)
        keep = [t for t in keep if t["h"] > 0.55 * big]  # ignore les silhouettes d'arrière-plan
        keep = sorted(sorted(keep, key=lambda t: -t["h"] * len(t["n"]))[:4], key=lambda t: np.median(t["x"]))
    return {"a": a, "b": b, "faces": keep, "corner": corner}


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
        faces: dict = {"faces": [], "corner": []}
        for kind, kept in faces.items():
            for f in s.get(kind, []):
                keep = [k for k, n in enumerate(f["n"]) if a <= n - offset < b]
                if keep:
                    kept.append({**f, "n": [f["n"][k] - offset for k in keep], **{c: [f[c][k] for k in keep] for c in ("x", "y", "act")}})
        shots.append({"a": a, "b": b, **faces})
    return {"count": count, "shots": shots, "cam": v.get("cam")}
