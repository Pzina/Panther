"""Serveur local : interface web et API JSON, accessible uniquement depuis cette machine."""
from __future__ import annotations

import io
import json
import re
import secrets
import shutil
import tempfile
import zipfile
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image
from starlette.background import BackgroundTask
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import analyze, captions, config
from .media import MediaError
from .reframe import LAYOUTS
from .store import VIDEO_EXT, Store

app = FastAPI(title="Panther Clip", docs_url=None, redoc_url=None)
LOCAL = ["127.0.0.1", "localhost"]
app.add_middleware(TrustedHostMiddleware, allowed_hosts=LOCAL)
store = Store()


@app.middleware("http")
async def same_origin(request: Request, call_next):
    """Un autre site ouvert dans le navigateur ne doit pas pouvoir piloter l'outil."""
    origin = request.headers.get("origin")
    if request.method != "GET" and origin and urlparse(origin).netloc != request.headers.get("host"):
        return JSONResponse({"detail": "Origine refusée."}, 403)
    return await call_next(request)


@app.exception_handler(MediaError)
async def media_error(_, e):
    return JSONResponse({"detail": str(e)}, 400)


@app.exception_handler(KeyError)
@app.exception_handler(StopIteration)
async def missing(_, e):
    return JSONResponse({"detail": "Élément introuvable."}, 404)


def public_settings() -> dict:
    s = config.load_settings()
    key = s.pop("anthropic_api_key")
    s["has_key"] = bool(key)
    s["claude"] = analyze.claude_available({"anthropic_api_key": key})
    s["has_logo"] = config.logo_path() is not None
    return s


@app.get("/api/config")
def get_config():
    return {
        "settings": public_settings(), "aspects": list(config.ASPECTS), "layouts": LAYOUTS, "lengths": list(analyze.LENGTHS),
        "templates": [{"id": k, "label": t["label"], "color": t["color"], "highlight": t["highlight"], "words": t["words"]}
                      for k, t in captions.TEMPLATES.items()],
        "hooks": [{"id": k, **v} for k, v in captions.HOOK_STYLES.items()], "fonts": list(captions.FONT_FILES),
        "emojis": [e for e in dict.fromkeys(analyze.ALL_EMOJIS) if (config.EMOJI / captions.emoji_file(e)).exists()],
    }


@app.put("/api/settings")
def put_settings(changes: dict = Body(...)):
    if "clip" in changes:
        changes["clip"] = clean_settings(changes["clip"])
    config.save_settings(changes)
    return public_settings()


@app.post("/api/logo")
async def post_logo(request: Request):
    raw = await request.body()
    try:
        im = Image.open(io.BytesIO(raw)).convert("RGBA")
    except (OSError, ValueError) as e:
        raise MediaError("Image de logo illisible.") from e
    im.thumbnail((600, 600))
    config.DATA.mkdir(parents=True, exist_ok=True)
    im.save(config.DATA / "logo.png")
    return public_settings()


@app.delete("/api/logo")
def delete_logo():
    (config.DATA / "logo.png").unlink(missing_ok=True)
    return public_settings()


def clean_settings(s: dict) -> dict:
    """Ne garde que des réglages connus et dans leurs bornes."""
    out = {k: v for k, v in s.items() if k in config.CLIP_DEFAULTS}
    allowed = {"aspect": config.ASPECTS, "layout": LAYOUTS, "template": captions.TEMPLATES, "hook_style": captions.HOOK_STYLES}
    for k, values in allowed.items():
        if k in out and out[k] not in values:
            del out[k]
    if out.get("font") not in captions.FONT_FILES and "font" in out:
        out["font"] = None
    for k in ("caption_color", "highlight_color"):
        if out.get(k) and not re.fullmatch(r"#[0-9a-fA-F]{6}", str(out[k])):
            out[k] = None
    for k, lo, hi in (("caption_size", 0.5, 2), ("caption_y", 0.05, 0.95), ("crop_x", 0, 1), ("hook_seconds", 0, 600), ("max_words", 1, 10)):
        if out.get(k) is not None:
            try:
                out[k] = min(hi, max(lo, float(out[k])))
            except (TypeError, ValueError):
                del out[k]
    return out


# ---- projets

@app.put("/api/uploads")
async def upload(request: Request, name: str):
    name = Path(name.replace("\\", "/")).name
    if Path(name).suffix.lower() not in VIDEO_EXT:
        raise MediaError("Format non pris en charge. Utilisez MP4, MOV, MKV, WEBM ou AVI.")
    uid = secrets.token_hex(5)
    folder = config.DATA / "uploads" / uid
    folder.mkdir(parents=True)
    try:
        with open(folder / name, "wb") as f:
            async for chunk in request.stream():
                f.write(chunk)
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return {"upload": uid}


@app.post("/api/projects")
def create(body: dict = Body(...)):
    o = body.get("opts") or {}
    opts = {
        "aspect": o.get("aspect") if o.get("aspect") in config.ASPECTS else None,
        "template": o.get("template") if o.get("template") in captions.TEMPLATES else None,
        "layout": o.get("layout") if o.get("layout") in LAYOUTS else None,
        "length": o.get("length") if o.get("length") in analyze.LENGTHS else "auto",
        "genre": o.get("genre") if o.get("genre") in analyze.GENRES else "auto",
        "language": o["language"] if re.fullmatch(r"[a-z]{2,3}", str(o.get("language") or "")) else None,
        "prompt": str(o.get("prompt") or "")[:500], "engine": "local" if o.get("engine") == "local" else "auto",
        "count": min(40, max(0, int(o.get("count") or 0))), "start": max(0.0, float(o.get("start") or 0)), "end": max(0.0, float(o.get("end") or 0)),
    }
    return store.create(opts, str(body.get("url") or "").strip(), str(body.get("path") or ""), str(body.get("upload") or ""))


@app.get("/api/projects")
def projects():
    items = sorted(store.projects.values(), key=lambda p: -p["created"])
    return [{**{k: p[k] for k in ("id", "title", "created", "status", "progress", "error")}, "clips": len(p["clips"]),
             "best": max((c["score"] for c in p["clips"]), default=None), "duration": (p["info"] or {}).get("duration")} for p in items]


@app.get("/api/projects/{pid}")
def project(pid: str):
    p = store.get(pid)
    if p["status"] != "ready":
        return p
    words = store.transcript(pid)["words"]
    return {**p, "clips": [{**c, "text": " ".join(w["w"] for w in words[c["i0"]:c["i1"] + 1])} for c in p["clips"]]}


@app.delete("/api/projects/{pid}")
def delete(pid: str):
    store.delete(pid)
    return {}


@app.post("/api/projects/{pid}/retry")
def retry(pid: str):
    p = store.get(pid)
    if p["status"] == "error":
        with store.lock:
            p.update(status="queued", error=None)
            store.save(p)
        store.enqueue(1, "project", pid)
    return p


@app.get("/api/projects/{pid}/poster")
def poster(pid: str):
    store.get(pid)
    f = store.dir(pid) / "poster.jpg"
    if not f.exists():
        raise HTTPException(404)
    return FileResponse(f)


# ---- clips

def merge(clip: dict, body: dict, n_words: int) -> dict:
    """Applique un brouillon d'éditeur à une copie du clip, en validant chaque champ."""
    c = json.loads(json.dumps(clip))
    for k, limit in (("title", 200), ("hook", 160), ("description", 2000)):
        if k in body:
            c[k] = str(body[k])[:limit]
    if "hashtags" in body:
        c["hashtags"] = [str(h)[:60] for h in body["hashtags"]][:15]
    if "i0" in body and "i1" in body:
        i0, i1 = int(body["i0"]), int(body["i1"])
        if not 0 <= i0 <= i1 < n_words:
            raise MediaError("Début ou fin de clip invalide.")
        c["i0"], c["i1"] = i0, i1
    if "settings" in body:
        c["settings"].update(clean_settings(body["settings"]))
    if "edits" in body:
        edits = {}
        for i, e in body["edits"].items():
            if not str(i).isdigit() or not isinstance(e, dict):
                continue
            row = {k: bool(e[k]) for k in ("off", "kw") if k in e}
            if "w" in e and str(e["w"]).strip():
                row["w"] = str(e["w"]).strip()[:60]
            if "emoji" in e:
                row["emoji"] = str(e["emoji"])[:12] if e["emoji"] else None
            if row:
                edits[str(i)] = row
        c["edits"] = edits
    return c


@app.get("/api/projects/{pid}/clips/{cid}/words")
def clip_words(pid: str, cid: str, pad: int = 60):
    c, words = store.clip(pid, cid), store.transcript(pid)["words"]
    a, b = max(0, c["i0"] - pad), min(len(words), c["i1"] + 1 + pad)
    from .lexicon import FILLERS, norm
    return {"from": a, "total": len(words), "words": [{**w, "filler": norm(w["w"]) in FILLERS} for w in words[a:b]]}


@app.patch("/api/projects/{pid}/clips/{cid}")
def patch_clip(pid: str, cid: str, body: dict = Body(...)):
    words = store.transcript(pid)["words"]
    with store.lock:
        p, c = store.get(pid), store.clip(pid, cid)
        c.update(merge(c, body, len(words)))
        c["start"], c["end"] = round(words[c["i0"]]["s"], 2), round(words[c["i1"]]["e"], 2)
        store.save(p)
    if body.get("render"):
        store.queue_render(pid, cid)
    return c


@app.post("/api/projects/{pid}/clips/{cid}/render")
def render_clip(pid: str, cid: str):
    store.queue_render(pid, cid)
    return store.clip(pid, cid)["render"]


@app.post("/api/projects/{pid}/clips/{cid}/preview")
def preview(pid: str, cid: str, t: float = 0, word: int | None = None, body: dict = Body(...)):
    draft = merge(store.clip(pid, cid), body, len(store.transcript(pid)["words"]))
    img, duration, t = store.preview(pid, draft, t, word)
    return Response(img, media_type="image/jpeg", headers={"X-Duration": f"{duration:.2f}", "X-Time": f"{t:.2f}", "Cache-Control": "no-store"})


def clip_path(pid: str, c: dict, ext: str) -> Path:
    return store.dir(pid) / "clips" / f"{c['id']}-{c['render']['version']}{ext}"


def clip_file(pid: str, cid: str, ext: str) -> Path:
    f = clip_path(pid, store.clip(pid, cid), ext)
    if not f.exists():
        raise HTTPException(404, "Ce clip n'est pas encore rendu.")
    return f


def nice_name(c: dict) -> str:
    return (re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "", c["title"]).strip(" .")[:80] or "clip") + ".mp4"


@app.get("/api/projects/{pid}/clips/{cid}/video")
def video(pid: str, cid: str, download: bool = False):
    f = clip_file(pid, cid, ".mp4")
    return FileResponse(f, media_type="video/mp4", filename=nice_name(store.clip(pid, cid)) if download else None)


@app.get("/api/projects/{pid}/clips/{cid}/thumb")
def thumb(pid: str, cid: str):
    return FileResponse(clip_file(pid, cid, ".jpg"))


@app.get("/api/projects/{pid}/zip")
def bundle(pid: str):
    p = store.get(pid)
    tmp = tempfile.NamedTemporaryFile(suffix=".zip", delete=False)
    with tmp, zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
        for n, c in enumerate(p["clips"], 1):
            f = clip_path(pid, c, ".mp4")
            if f.exists():
                name = f"{n:02d} - {nice_name(c)}"
                z.write(f, name)
                z.writestr(name[:-4] + ".txt", f"{c['title']}\n\n{c['description']}\n\n{' '.join(c['hashtags'])}\n")
    return FileResponse(tmp.name, media_type="application/zip", filename="clips.zip", background=BackgroundTask(Path(tmp.name).unlink, True))


@lru_cache
def template_animation(tid: str) -> bytes:
    """Aperçu animé d'un modèle, dessiné par le même code que le rendu final."""
    import numpy as np

    st = captions.style_of({"template": tid, "caption_size": 1.15})
    text = [("Voici", 0), ("vos", 0), ("sous-titres", 1), ("animés", 0)]
    words = [{"w": w, "s": n * 0.4, "e": n * 0.4 + 0.38, "kw": bool(k), "emoji": None} for n, (w, k) in enumerate(text)]
    pages, painter, frames = captions.pages(words, st), captions.CaptionPainter(st, 800, 1080), []
    for t in np.arange(0, 1.6, 0.4):
        page = next(i for i, p in enumerate(pages) if p["s"] <= t + 1e-6 < p["e"])
        active = max(i for i, w in enumerate(pages[page]["words"]) if w["s"] <= t + 1e-6)
        img = np.full((330, 800, 3), (46, 38, 34), np.uint8)
        sp = painter.sprite(page, pages[page], active, False)
        captions.blend(img, sp, 0, (330 - sp.shape[0]) // 2)
        frames.append(Image.fromarray(img[..., ::-1]).resize((400, 165), Image.LANCZOS))
    out = io.BytesIO()
    frames[0].save(out, "WEBP", save_all=True, append_images=frames[1:], duration=400, loop=0, quality=80)
    return out.getvalue()


@app.get("/api/templates/{tid}.webp")
def template(tid: str):
    if tid not in captions.TEMPLATES:
        raise HTTPException(404)
    return Response(template_animation(tid), media_type="image/webp", headers={"Cache-Control": "max-age=86400"})


app.mount("/fonts", StaticFiles(directory=config.FONTS))
app.mount("/", StaticFiles(directory=config.STATIC, html=True))
