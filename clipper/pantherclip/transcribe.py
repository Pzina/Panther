"""Transcription locale avec faster-whisper, avec un horodatage par mot."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from .lexicon import STARTERS, norm
from .media import MediaError, read_audio

PUNCT = re.compile(r"^[^\w]+$")


@lru_cache(maxsize=1)
def _load(name: str):
    import ctranslate2
    from faster_whisper import WhisperModel

    gpu = ctranslate2.get_cuda_device_count() > 0
    if name == "auto":
        name = "large-v3-turbo" if gpu else "small"
    if gpu:
        try:
            return WhisperModel(name, device="cuda", compute_type="float16")
        except (RuntimeError, ValueError):
            pass  # pilotes CUDA incomplets : on continue sur le processeur
    return WhisperModel(name, device="cpu", compute_type="int8")


def tidy(raw: list[tuple[str, float, float]], spaced: bool = True) -> list[dict]:
    """Recolle la ponctuation isolée (« ? » en français) et les morceaux de mots (« va-t-il »)."""
    words: list[dict] = []
    for text, s, e in raw:
        clean = text.strip()
        if not clean:
            continue
        if words and PUNCT.match(clean):
            words[-1]["w"] += ("\u00a0" if text.startswith(" ") else "") + clean
        elif words and spaced and not text.startswith(" ") and s - words[-1]["e"] < 0.5:
            words[-1]["w"] += clean
        else:
            words.append({"w": clean, "s": round(s, 3), "e": round(e, 3)})
            continue
        words[-1]["e"] = round(max(words[-1]["e"], e), 3)
    return words


def transcribe(path: Path, start: float, end: float, language: str | None, model_name: str, on_progress) -> dict:
    try:
        model = _load(model_name)
    except Exception as e:
        raise MediaError(
            "Le modèle de transcription n'a pas pu être chargé. Au premier lancement, une connexion "
            f"internet est nécessaire pour le télécharger (huggingface.co). Détail : {e}") from e
    # Son décodé par ffmpeg : le décodeur interne de faster-whisper casse avec les versions récentes de PyAV.
    audio = read_audio(path, start, end - start, 16000, 1)[:, 0]
    if not len(audio):
        raise MediaError("La piste audio de cette vidéo est illisible.")
    segments, info = model.transcribe(
        audio, language=language or None, word_timestamps=True, vad_filter=True,
        condition_on_previous_text=False, beam_size=5)
    raw = []
    for seg in segments:
        raw += [(w.word, w.start + start, w.end + start) for w in (seg.words or [])]
        on_progress(min(0.99, seg.end / max(1e-3, end - start)))
    return {"language": info.language, "words": tidy(raw, info.language not in ("ja", "zh", "th", "yue"))}


def restarts(before: str, word: str) -> bool:
    """Whisper oublie parfois le point entre deux phrases : « …over here Look at this ». La majuscule d'un mot courant la trahit."""
    return word[:1].isupper() and (len(word) == 1 or word[1:2].islower()) and norm(word) in STARTERS and not re.search(r"[,;:.!?…]\W*$", before)


def sentences(words: list[dict], max_words: int = 45) -> list[dict]:
    """Regroupe les mots en phrases : {i0, i1 (inclus), s, e, text}."""
    out, i0 = [], 0
    for i, w in enumerate(words):
        last = i == len(words) - 1
        gap = 0 if last else words[i + 1]["s"] - w["e"]
        ends = re.search(r"[.!?…][\"»”)]*$", w["w"].replace("\u00a0", ""))
        fresh = not last and i - i0 >= 2 and restarts(w["w"], words[i + 1]["w"])
        if last or ends or fresh or gap > 1.0 or i - i0 + 1 >= max_words:
            out.append({"i0": i0, "i1": i, "s": words[i0]["s"], "e": w["e"],
                        "text": " ".join(x["w"] for x in words[i0:i + 1])})
            i0 = i + 1
    return out
