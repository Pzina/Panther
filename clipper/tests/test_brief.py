import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from pantherclip import analyze, brief, config, media, render
from pantherclip.media import Info

NBA = (Path(__file__).parent / "consignes_nba.txt").read_text(encoding="utf-8")


def talk(n=40):
    """n phrases de 5 mots, 2 s chacune."""
    return [{"w": w, "s": k * 2 + j * 0.35, "e": k * 2 + j * 0.35 + 0.3} for k in range(n) for j, w in enumerate(["Voici", "la", "phrase", "numéro", f"{k}."])]


@pytest.mark.parametrize("text, settings", [
    ("Pas de emoji sur les vidéos", {"emojis": False}),
    ("ne mets pas d'emojis", {"emojis": False}),
    ("sans emojis ni accroche, sous-titres jaunes", {"emojis": False, "hook_on": False, "caption_color": "#FFE600"}),
    ("Enlève les emojis et les zooms", {"emojis": False, "auto_zoom": False}),
    ("Pas d'emojis mais des sous-titres plus gros", {"emojis": False, "caption_size": 1.25}),
    ("Pas de sous-titres", {"captions": False}),
    ("Garde les silences", {"remove_pauses": False}),
    ("No emojis. Don't use zooms.", {"emojis": False, "auto_zoom": False}),
    ("Format carré", {"aspect": "1:1"}),
    ("sans fautes dans les sous-titres", {}),
    ("Pas trop d'emojis", {}),
])
def test_consignes_simples(text, settings):
    p = brief.parse_local(text)
    assert p["settings"] == settings
    assert bool(p["ignored"]) == (not settings)


@pytest.mark.parametrize("text, length", [
    ("clips entre 30 et 60 secondes", [30, 60]), ("clips de moins de 30 secondes", [12, 30]),
    ("Pas de clips de plus de 45 secondes", [18, 45]), ("Vidéos d'1 min 30 max", [36, 90]), ("L'accroche doit rester 3 secondes", None),
])
def test_durees(text, length):
    assert brief.parse_local(text)["length"] == length


def test_brief_long_en_anglais():
    p = brief.parse_local(NBA)
    assert p["settings"]["cold_open"] and p["settings"]["pace"] == "rapide" and p["action"] and p["language"] == "fr"
    assert p["length"] is None and p["count"] == 0
    assert any("Sources autorisées" in x for x in p["ignored"])


def test_sans_consigne_rien_ne_change():
    tr, env = {"words": talk(), "language": "fr"}, np.full(1700, 0.1)
    base = analyze.find_clips({}, tr, env, {"engine": "local"}, "t")
    assert base == analyze.find_clips({}, tr, env, {"engine": "local", "brief": "  \n"}, "t")
    assert base["plan"] is None
    d = config.CLIP_DEFAULTS
    assert d["emojis"] and d["pace"] == "normal" and not d["cold_open"]


def test_traduction_impossible_sans_claude_est_signalee():
    r = analyze.find_clips({}, {"words": talk(), "language": "en"}, np.full(1700, 0.1), {"engine": "local", "brief": "Sous-titres en français"}, "t")
    assert any("demande Claude" in x for x in r["plan"]["ignored"]) and not r["plan"]["applied"]


def _clip(**st):
    return {"i0": 0, "i1": 49, "settings": {**config.CLIP_DEFAULTS, **st}, "edits": {}, "keywords": [], "emojis": {}, "teaser": [10.0, 12.5]}


INFO = Info(80.0, 1280, 720, "25", True, "bt709")


def test_ouverture_sur_le_moment_fort():
    tr, env, info = {"words": talk()}, np.full(1700, 0.1), INFO
    a = render.make_timeline(tr, _clip(), env, info)
    b = render.make_timeline(tr, _clip(cold_open=True), env, info)
    assert len(a.lead) == 0 and len(b.src) == len(a.src) + len(b.lead)
    assert b.start + b.src[0] / info.rate == pytest.approx(10, abs=0.05)
    assert (b.src[len(b.lead):] == a.src).all()
    assert sum(e - s for s, e in b.runs()) == len(b.src)  # le son suit exactement les images
    times = [w["s"] for w in b.words]
    assert times == sorted(times)
    # Un moment fort déjà au début du clip n'est pas joué deux fois.
    assert len(render.make_timeline(tr, {**_clip(cold_open=True), "teaser": [0.3, 2.5]}, env, info).lead) == 0


def test_rythme_rapide_raccourcit():
    words = [{**w, "s": w["s"] * 1.3, "e": w["s"] * 1.3 + 0.2} for w in talk()]
    env = np.zeros(2200)
    for w in words:
        env[int(w["s"] * 20):int(w["e"] * 20) + 1] = 0.2
    d = [render.make_timeline({"words": words}, _clip(pace=p), env, INFO).duration for p in ("normal", "rapide")]
    assert d[1] < d[0]


def test_sous_titres_traduits():
    words = [{**w, "i": i, "kw": False, "emoji": None} for i, w in enumerate(talk(2))]
    out = render.translated(words, {"lines": [{"i0": 0, "i1": 4, "text": "Quel dunk incroyable !"}], "keywords": ["dunk"], "emojis": {"dunk": "🏀"}})
    head = [w for w in out if w["i"] == -1]
    assert [w["w"].replace("\u00a0", " ") for w in head] == ["Quel", "dunk", "incroyable !"]
    assert head[1]["kw"] and head[1]["emoji"] == "🏀"
    assert head[0]["s"] == words[0]["s"] and head[-1]["e"] == pytest.approx(words[4]["e"])
    assert [w["i"] for w in out[3:]] == [5, 6, 7, 8, 9]  # phrase sans traduction : l'original reste


def test_claude_recoit_les_consignes(monkeypatch):
    calls = []

    def fake(settings, system, prompt, schema, effort):
        calls.append(prompt)
        if "settings" in schema.model_fields:
            return schema(settings=[{"name": "emojis", "value": "non"}, {"name": "caption_y", "value": "n'importe quoi"}, {"name": "template", "value": "inconnu"}],
                          min_seconds=0, max_seconds=30, count=0, language="fr", action=True, editorial=["Ton vif"], unsupported=["Musique : non disponible"])
        grade = {f"{k}{x}": (50 if not x else "ok") for k in analyze.CRITERIA for x in ("", "_why")}
        return schema(clips=[dict(start=2, end=12, title="T", hook_text="H", description="d", hashtags=["nba"], keywords=["dunk"],
                                  emojis=[], strong_moment=8, skip=[5], captions=[{"sentence": n, "text": f"Phrase {n}, quel dunk"} for n in range(13)], **grade)])

    monkeypatch.setattr(analyze, "claude_available", lambda s: True)
    monkeypatch.setattr(analyze, "_call", fake)
    r = analyze.find_clips({}, {"words": talk(), "language": "en"}, np.full(1700, 0.1), {"brief": NBA}, "t")
    c = r["clips"][0]
    assert r["engine"] == "claude" and r["plan"]["settings"] == {"emojis": False}
    assert NBA.strip() in calls[1] and "Traduis" in calls[1]
    assert c["translation"]["lang"] == "fr" and [x["i0"] for x in c["translation"]["lines"]] == [n * 5 for n in range(2, 13)]
    assert set(c["edits"]) == {"25", "26", "27", "28", "29"}
    assert 14 <= c["teaser"][0] <= 18
    json.dumps(r)
    calls.clear()
    monkeypatch.setattr(analyze, "_ask_claude", lambda s, p, b, t: calls.append((p, b, t)) or [])
    analyze.find_clips({}, {"words": talk(), "language": "en"}, np.full(1700, 0.1), {}, "t")
    assert len(calls) == 1 and "consignes" not in calls[0][0] and calls[0][1:] == (False, False)


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    f = tmp_path_factory.mktemp("v") / "v.mp4"
    subprocess.run([media.ffmpeg(), "-v", "error", "-f", "lavfi", "-i", "testsrc=s=320x180:r=25:d=12", "-f", "lavfi", "-i", "sine=d=12", "-shortest", str(f)], check=True)
    return f


def test_rendu_avec_ouverture_puis_annulation(video, tmp_path):
    info, tr, env = media.probe(video), {"words": talk(6)}, np.full(260, 0.1)
    clip = {**_clip(cold_open=True), "i1": 29, "hook": "Titre", "teaser": [8.0, 10.0]}
    clip["settings"]["aspect"] = "1:1"
    r = render.render(video, info, clip, tr, env, None, "auto", tmp_path / "a.mp4")
    out = media.probe(tmp_path / "a.mp4")
    assert r["duration"] > 13 and out.duration == pytest.approx(r["duration"], abs=0.1) and out.has_audio

    def stop(v):
        raise KeyError("annulé")

    with pytest.raises(KeyError):  # ne doit pas rester bloqué sur ffmpeg
        render.render(video, info, clip, tr, env, None, "auto", tmp_path / "b.mp4", stop)
    assert not list(tmp_path.glob("b*"))


def test_ouverture_traduite_en_partie():
    words = [{**w, "i": i, "kw": False, "emoji": None, "lead": i in (3, 4)} for i, w in enumerate(talk(1))]
    out = render.translated(words[3:], {"lines": [{"i0": 0, "i1": 4, "text": "un deux trois quatre cinq"}]})
    assert [w["w"] for w in out] == ["quatre", "cinq"]
