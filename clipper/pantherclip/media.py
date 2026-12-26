"""Accès ffmpeg : sonde, décodage d'images et de son, téléchargement."""
from __future__ import annotations

import shutil
import subprocess
from dataclasses import asdict, dataclass
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

import av
import numpy as np

SR = 48000


class MediaError(RuntimeError):
    """Erreur dont le message peut être montré tel quel à l'utilisateur."""


@lru_cache
def ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


@dataclass
class Info:
    duration: float
    width: int
    height: int
    fps: str  # cadence de travail, sous forme de fraction
    has_audio: bool
    matrix: str  # matrice couleur à l'entrée

    @property
    def rate(self) -> float:
        return float(Fraction(self.fps))

    def dict(self) -> dict:
        return asdict(self)


def probe(path: str | Path) -> Info:
    try:
        with av.open(str(path)) as c:
            if not c.streams.video:
                raise MediaError("Ce fichier ne contient pas de vidéo.")
            v = c.streams.video[0]
            duration = 0.0
            if c.duration:
                duration = c.duration / av.time_base
            elif v.duration and v.time_base:
                duration = float(v.duration * v.time_base)
            fps = v.average_rate or v.guessed_rate or Fraction(30)
            has_audio = bool(c.streams.audio)
            frame = next(c.decode(v))
            w, h = frame.width, frame.height
            if abs(getattr(frame, "rotation", 0) or 0) % 180 == 90:
                w, h = h, w
            tagged = int(getattr(frame, "colorspace", 2) or 2)
    except MediaError:
        raise
    except (av.FFmpegError, StopIteration, OSError) as e:
        raise MediaError(f"Vidéo illisible : {e}") from e
    if duration <= 0:
        raise MediaError("Impossible de lire la durée de la vidéo.")
    if fps < 20:
        fps = Fraction(30)
    while fps > 31:
        fps /= 2
    # Une vidéo HD sans étiquette couleur est en pratique du BT.709, alors que ffmpeg suppose BT.601.
    matrix = "bt709" if tagged == 2 and h >= 720 else "auto"
    return Info(duration, w, h, str(Fraction(fps).limit_denominator(1001)), has_audio, matrix)


def read_frames(path, info: Info, start: float, count: int, width: int, height: int):
    """Génère `count` images BGR à la cadence de travail, à partir de `start`."""
    vf = f"fps={info.fps},scale={width}:{height}:flags=bilinear:in_color_matrix={info.matrix}"
    cmd = [ffmpeg(), "-v", "error", "-nostdin", "-ss", f"{max(0, start):.4f}", "-i", str(path),
           "-an", "-sn", "-vf", vf, "-frames:v", str(count), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    size = width * height * 3
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=size * 2)
    last, n = None, 0
    try:
        while n < count:
            buf = p.stdout.read(size)
            if len(buf) < size:
                break
            last = np.frombuffer(buf, np.uint8).reshape(height, width, 3)
            n += 1
            yield last
        # Fin de fichier un peu avant la durée annoncée : on prolonge la dernière image.
        while last is not None and n < count:
            n += 1
            yield last
    finally:
        p.stdout.close()
        p.terminate()
        p.wait()
    if last is None:
        raise MediaError("Aucune image décodée sur ce passage de la vidéo.")


def read_audio(path, start: float, duration: float, sr: int = SR, channels: int = 2) -> np.ndarray:
    cmd = [ffmpeg(), "-v", "error", "-nostdin", "-ss", f"{max(0, start):.4f}", "-i", str(path),
           "-t", f"{duration:.4f}", "-vn", "-ac", str(channels), "-ar", str(sr), "-f", "f32le", "-"]
    raw = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
    raw = raw[: len(raw) // (4 * channels) * 4 * channels]
    return np.frombuffer(raw, np.float32).reshape(-1, channels)


def loudness_envelope(path, duration: float, step: float = 0.05) -> np.ndarray:
    """Volume RMS par pas de 50 ms, lu par tranches pour rester léger sur les longues vidéos."""
    sr, chunk = 16000, 600.0
    hop = int(sr * step)
    out, t = [], 0.0
    while t < duration:
        a = read_audio(path, t, min(chunk, duration - t), sr, 1)[:, 0]
        a = a[: len(a) // hop * hop]
        if not len(a):
            break
        out.append(np.sqrt((a.reshape(-1, hop) ** 2).mean(axis=1)))
        t += chunk
    return np.concatenate(out) if out else np.zeros(1, np.float32)


def download(url: str, dest: Path, on_progress, cookies_browser: str = "") -> tuple[Path, str]:
    """Télécharge une vidéo (YouTube, Twitch, Vimeo...) et renvoie (fichier, titre)."""
    import yt_dlp

    def hook(d):
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if total:
                on_progress(min(0.99, d.get("downloaded_bytes", 0) / total))

    opts = {
        "format": "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/bv*[height<=1080]+ba/b[height<=1080]/b",
        "merge_output_format": "mp4",
        "outtmpl": str(dest / "source.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "ffmpeg_location": ffmpeg(),
        "progress_hooks": [hook],
        "js_runtimes": {"deno": {}, "node": {}},
    }
    if cookies_browser:
        opts["cookiesfrombrowser"] = (cookies_browser,)
    try:
        with yt_dlp.YoutubeDL(opts) as y:
            meta = y.extract_info(url, download=True)
    except yt_dlp.utils.DownloadError as e:
        msg = str(e).replace("ERROR: ", "").split("\n")[0]
        if "not a bot" in msg:
            msg = ("YouTube demande de confirmer que vous n'êtes pas un robot. Réessayez dans un instant. Si cela continue, choisissez dans "
                   "Réglages > Cookies le navigateur où vous êtes connecté à YouTube, ou importez le fichier de la vidéo.")
        raise MediaError(f"Téléchargement impossible : {msg}") from e
    files = [f for f in dest.glob("source.*") if f.suffix not in (".part", ".ytdl")]
    if not files:
        raise MediaError("Le téléchargement n'a produit aucun fichier.")
    return max(files, key=lambda f: f.stat().st_size), meta.get("title") or url
