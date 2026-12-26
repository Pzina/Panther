"""Projets sur disque et file de travaux (un seul travail lourd à la fois)."""
from __future__ import annotations

import itertools
import json
import logging
import queue
import re
import secrets
import shutil
import threading
import time
from pathlib import Path

import numpy as np

from . import analyze, config, media, render, transcribe, vision
from .media import MediaError

log = logging.getLogger("pantherclip")
ID = re.compile(r"^[a-z0-9]{6,20}$")
BUSY = ("queued", "import", "transcription", "analyse")
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".mpg", ".mpeg", ".ts", ".flv", ".wmv", ".3gp"}


class Cancelled(Exception):
    pass


class Store:
    def __init__(self):
        self.lock = threading.RLock()
        self.projects: dict[str, dict] = {}
        self.tasks: queue.PriorityQueue = queue.PriorityQueue()
        self.seq = itertools.count()
        self.vision_lock = threading.Lock()
        config.PROJECTS.mkdir(parents=True, exist_ok=True)
        for f in config.PROJECTS.glob("*/project.json"):
            try:
                p = json.loads(f.read_text("utf-8"))
            except json.JSONDecodeError:
                log.warning("Projet illisible ignoré : %s", f)
                continue
            if p["status"] in BUSY:
                p.update(status="error", error="Traitement interrompu à la fermeture. Relancez-le pour reprendre.")
            for c in p.get("clips", []):
                c["settings"] = {**config.CLIP_DEFAULTS, **c["settings"]}  # réglages apparus depuis
                if c["render"]["status"] in ("queued", "running"):
                    c["render"].update(status="error", error="Rendu interrompu à la fermeture.")
            self.projects[p["id"]] = p
        threading.Thread(target=self._work, daemon=True).start()

    # ---- accès

    def dir(self, pid: str) -> Path:
        return config.PROJECTS / pid

    def get(self, pid: str) -> dict:
        with self.lock:
            if not ID.match(pid) or pid not in self.projects:
                raise KeyError(pid)
            return self.projects[pid]

    def clip(self, pid: str, cid: str) -> dict:
        return next(c for c in self.get(pid)["clips"] if c["id"] == cid)

    def save(self, p: dict) -> None:
        with self.lock:
            if p["id"] not in self.projects:
                raise Cancelled
            config.write_json(self.dir(p["id"]) / "project.json", p)

    def source(self, p: dict) -> Path:
        path = Path(p["source"])
        return path if path.is_absolute() else self.dir(p["id"]) / path

    def info(self, p: dict) -> media.Info:
        return media.Info(**p["info"])

    def genre(self, p: dict) -> str:
        return "action" if (p.get("plan") or {}).get("action") else p["opts"].get("genre", "auto")

    def transcript(self, pid: str) -> dict:
        return json.loads((self.dir(pid) / "transcript.json").read_text("utf-8"))

    def env(self, pid: str) -> np.ndarray:
        return np.load(self.dir(pid) / "volume.npy")

    # ---- création et suppression

    def create(self, opts: dict, url: str = "", path: str = "", upload: str = "") -> dict:
        pid = secrets.token_hex(5)
        p = {"id": pid, "created": time.time(), "title": "", "url": url, "source": "", "opts": opts, "status": "queued", "progress": 0,
             "error": None, "warning": None, "engine": None, "language": None, "info": None, "clips": []}
        folder = self.dir(pid)
        if path:
            f = Path(path.strip().strip('"').strip("'")).expanduser()
            if not f.is_file() or f.suffix.lower() not in VIDEO_EXT:
                raise MediaError("Aucune vidéo à cet emplacement.")
            p.update(source=str(f.resolve()), title=f.stem)
        elif upload:
            src = config.DATA / "uploads" / upload if ID.match(upload) else None
            files = list(src.iterdir()) if src and src.is_dir() else []
            if not files:
                raise MediaError("Envoi introuvable, recommencez l'import.")
            folder.mkdir(parents=True)
            name = "source" + files[0].suffix.lower()
            p.update(source=name, title=files[0].stem)
            shutil.move(files[0], folder / name)
            src.rmdir()
        elif re.match(r"https?://", url):
            p["title"] = url
        else:
            raise MediaError("Indiquez un lien http(s), un fichier ou un chemin de vidéo.")
        folder.mkdir(parents=True, exist_ok=True)
        with self.lock:
            self.projects[pid] = p
            self.save(p)
        self.enqueue(1, "project", pid)
        return p

    def redo(self, pid: str, brief: str, engine: str | None = None) -> dict:
        with self.lock:
            p = self.get(pid)
            if p["status"] != "ready":
                raise MediaError("Attendez la fin du traitement en cours.")
            p["opts"].update(brief=brief, engine=engine or p["opts"].get("engine", "auto"))
            p.update(status="queued", progress=0, error=None, warning=None, plan=None, clips=[])
            self.save(p)
        self.enqueue(1, "project", pid)
        return p

    def delete(self, pid: str) -> None:
        with self.lock:
            self.get(pid)
            del self.projects[pid]
        shutil.rmtree(self.dir(pid), ignore_errors=True)

    # ---- file de travaux

    def enqueue(self, priority: int, kind: str, pid: str, cid: str = "") -> None:
        self.tasks.put((priority, next(self.seq), kind, pid, cid))

    def queue_render(self, pid: str, cid: str, priority: int = 0) -> None:
        with self.lock:
            p, c = self.get(pid), self.clip(pid, cid)
            if c["render"]["status"] == "queued":
                return
            c["render"].update(status="queued", progress=0, error=None)
            self.save(p)
        self.enqueue(priority, "clip", pid, cid)

    def _work(self) -> None:
        while True:
            _, _, kind, pid, cid = self.tasks.get()
            try:
                self._process(pid) if kind == "project" else self._render(pid, cid)
            except (Cancelled, KeyError, StopIteration):
                pass  # projet supprimé entre-temps
            except Exception as e:
                known = isinstance(e, MediaError)
                if not known:
                    log.exception("Échec du travail %s %s", kind, pid)
                message = str(e) if known else f"Erreur inattendue : {e}"
                try:
                    with self.lock:
                        p = self.get(pid)
                        if kind == "project":
                            p.update(status="error", error=message)
                        else:
                            self.clip(pid, cid)["render"].update(status="error", error=message)
                        self.save(p)
                except (Cancelled, KeyError, StopIteration):
                    pass
            if pid not in self.projects:
                shutil.rmtree(self.dir(pid), ignore_errors=True)

    def _stage(self, p: dict, status: str):
        with self.lock:
            p.update(status=status, progress=0)
            self.save(p)

        def progress(v: float):
            if p["id"] not in self.projects:
                raise Cancelled
            p["progress"] = round(float(v), 3)
        return progress

    def _process(self, pid: str) -> None:
        """Import, transcription puis choix des clips. Chaque étape terminée est réutilisée en cas de relance."""
        p, folder, settings = self.get(pid), self.dir(pid), config.load_settings()
        progress = self._stage(p, "import")
        if not p["source"]:
            f, title = media.download(p["url"], folder, progress, settings["cookies_browser"])
            p.update(source=f.name, title=title)
            self.save(p)
        src = self.source(p)
        info = media.probe(src)
        if not info.has_audio:
            raise MediaError("Cette vidéo n'a pas de piste audio.")
        p["info"] = info.dict()
        poster = folder / "poster.jpg"
        if not poster.exists():
            import cv2
            h = 360
            w = max(2, round(h * info.width / info.height / 2) * 2)
            img = next(media.read_frames(src, info, info.duration * 0.15, 1, w, h))
            poster.write_bytes(cv2.imencode(".jpg", img)[1].tobytes())

        start = min(max(0.0, float(p["opts"].get("start") or 0)), max(0.0, info.duration - 1))
        end = min(info.duration, float(p["opts"].get("end") or 0) or info.duration)
        if end <= start:
            raise MediaError("La plage de temps choisie est vide.")
        progress = self._stage(p, "transcription")
        if not (folder / "transcript.json").exists():
            tr = transcribe.transcribe(src, start, end, p["opts"].get("language"), settings["whisper_model"], progress)
            config.write_json(folder / "transcript.json", tr)
        tr = self.transcript(pid)
        p["language"] = tr["language"]

        self._stage(p, "analyse")
        if not (folder / "volume.npy").exists():
            np.save(folder / "volume.npy", media.loudness_envelope(src, info.duration))
        env = self.env(pid)
        res = analyze.find_clips(settings, tr, env, p["opts"], p["title"])
        plan = res["plan"]
        shutil.rmtree(folder / "clips", ignore_errors=True)  # rendus d'un passage précédent
        clips = []
        for c in res["clips"]:
            st = {**settings["clip"], **{k: v for k, v in p["opts"].items() if k in ("aspect", "template", "layout") and v}, **(plan["settings"] if plan else {})}
            clips.append({**{k: c[k] for k in ("i0", "i1", "title", "hook", "description", "hashtags", "keywords", "emojis", "scores", "why", "score")},
                          "id": secrets.token_hex(4), "start": round(c["s"], 2), "end": round(c["e"], 2),
                          "grades": {k: analyze.grade(v) for k, v in c["scores"].items()}, "settings": st, "edits": c.get("edits", {}),
                          "teaser": c["teaser"], "translation": c.get("translation"),
                          "render": {"status": "idle", "progress": 0, "error": None, "version": 0, "duration": round(c["e"] - c["s"], 2), "layouts": []}})
        with self.lock:
            p.update(clips=clips, engine=res["engine"], warning=res["warning"], plan=plan, status="ready", progress=1)
            self.save(p)
        for c in clips:
            self.queue_render(pid, c["id"], 1)

    def vision(self, p: dict, tl: render.Timeline, progress=lambda v: None) -> dict:
        """Analyse d'image du clip, reprise d'une analyse précédente si elle couvre ce passage."""
        folder = self.dir(p["id"]) / "vision"
        a, b = tl.first, tl.first + tl.count
        with self.vision_lock:
            for f in folder.glob("*_*.json"):
                x, y = map(int, f.stem.split("_"))
                if x <= a and y >= b:
                    known = json.loads(f.read_text("utf-8"))
                    if "cam" in known:  # sinon, analyse d'une version précédente de l'outil : à refaire
                        return vision.crop(known, a - x, tl.count)
            info = self.info(p)
            margin = int(4 * info.rate)  # permet d'ajuster début et fin sans tout recalculer
            x, y = max(0, a - margin), max(b, min(int(info.duration * info.rate), b + margin))
            v = vision.analyse(self.source(p), info, x / info.rate, y - x, progress)
            config.write_json(folder / f"{x}_{y}.json", v)
            return vision.crop(v, a - x, tl.count)

    def _render(self, pid: str, cid: str) -> None:
        p = self.get(pid)
        with self.lock:
            clip = self.clip(pid, cid)
            clip["render"].update(status="running", progress=0, error=None)
            self.save(p)
            snap = json.loads(json.dumps(clip))

        def progress(lo: float, hi: float):
            def f(v: float):
                if pid not in self.projects or not any(c is clip for c in p["clips"]):
                    raise Cancelled  # projet supprimé ou clips refaits avec d'autres consignes
                clip["render"]["progress"] = round(lo + (hi - lo) * v, 3)
            return f

        tr, env, info, src = self.transcript(pid), self.env(pid), self.info(p), self.source(p)
        if not src.exists():
            raise MediaError(f"Vidéo source introuvable : {src}")
        tl = render.make_timeline(tr, snap, env, info)
        v = self.vision(p, tl, progress(0, 0.15))
        # Un fichier par version : sous Windows, on ne peut pas remplacer une vidéo ouverte dans le navigateur.
        folder, version = self.dir(pid) / "clips", snap["render"]["version"] + 1
        res = render.render(src, info, snap, tr, env, v, self.genre(p), folder / f"{cid}-{version}.mp4", progress(0.15, 1))
        with self.lock:
            r = clip["render"]
            r.update(version=version, **res)
            if r["status"] == "running":  # sinon un nouveau rendu a été demandé entre-temps
                r.update(status="done", progress=1)
            self.save(p)
        for old in folder.glob(f"{cid}-*"):
            if old.stem != f"{cid}-{version}":
                try:
                    old.unlink()
                except OSError:
                    pass  # encore en lecture, sera retiré au prochain rendu

    def preview(self, pid: str, draft: dict, t: float, word: int | None = None) -> tuple[bytes, float, float]:
        import cv2

        p = self.get(pid)
        tr, env, info = self.transcript(pid), self.env(pid), self.info(p)
        tl = render.make_timeline(tr, draft, env, info)
        v = self.vision(p, tl)
        if word is not None and draft["i0"] <= word <= draft["i1"]:
            t = tl.at(tr["words"][word]["s"]) + 0.05
        img = render.preview(self.source(p), info, draft, tr, env, v, self.genre(p), t)
        k = 640 / max(img.shape[:2])
        img = cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes(), tl.duration, t
