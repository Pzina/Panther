import numpy as np
import pytest

from pantherclip import analyze, captions, config, media, render, transcribe, vision
from pantherclip.lexicon import emoji_for, norm
from pantherclip.reframe import Reframer

INFO = media.Info(duration=60, width=1920, height=1080, fps="25", has_audio=True, matrix="auto")


def make_words(text, start=1.0, dur=0.3, gap=0.05):
    out, t = [], start
    for w in text.split():
        out.append({"w": w, "s": round(t, 3), "e": round(t + dur, 3)})
        t += dur + gap
    return out


def env(value=0.1, seconds=60):
    return np.full(int(seconds / 0.05), value, np.float32)


def clip_for(words, **st):
    return {"i0": 0, "i1": len(words) - 1, "keywords": [], "emojis": {}, "edits": {}, "hook": "Test",
            "settings": {**config.CLIP_DEFAULTS, "logo": False, **st}}


def timeline(words, e, **kw):
    c = clip_for(words, **{k: v for k, v in kw.items() if k != "edits"})
    c["edits"] = kw.get("edits", {})
    return render.Timeline(render.clip_words({"words": words}, c), c["settings"], e, INFO)


def test_ponctuation_francaise_et_mots_composes():
    raw = [(" Va", 0, .2), ("-t", .2, .3), ("-il", .3, .4), (" bien", .4, .6), (" ?", .6, .6), (" Oui.", 1, 1.2)]
    assert [w["w"] for w in transcribe.tidy(raw)] == ["Va-t-il", "bien\u00a0?", "Oui."]
    assert [s["text"] for s in transcribe.sentences(transcribe.tidy(raw))] == ["Va-t-il bien\u00a0?", "Oui."]


def test_normalisation_et_emojis():
    assert norm("l'Économie,") == "economie"
    assert emoji_for("j'ai") is None and emoji_for("argent") == "💰"


def test_silence_coupe_mais_rire_conserve():
    w = make_words("un deux trois quatre")
    for x in w[2:]:
        x["s"] += 2
        x["e"] += 2
    full = timeline(w, env(), remove_pauses=False).duration
    quiet = env()
    quiet[int(w[1]["e"] / .05) + 1:int(w[2]["s"] / .05)] = 0.001
    assert full - timeline(w, quiet).duration == pytest.approx(1.8, abs=0.1)
    assert timeline(w, env()).duration == pytest.approx(full)


def test_mots_coupes_et_euh():
    w = make_words("bonjour euh voici la suite")
    tl = timeline(w, env())
    assert [x["w"] for x in tl.words] == ["bonjour", "voici", "la", "suite"]
    assert len(timeline(w, env(), remove_fillers=False).words) == 5
    assert [x["w"] for x in timeline(w, env(), edits={"0": {"off": True}, "1": {"off": False}}).words] == ["euh", "voici", "la", "suite"]
    with pytest.raises(media.MediaError):
        timeline(w, env(), edits={str(i): {"off": True} for i in range(5)})


def test_son_et_image_restent_synchrones():
    w = make_words("un euh deux euh trois euh quatre")
    tl = timeline(w, env())
    samples = sum(round(b / tl.fps * media.SR) - round(a / tl.fps * media.SR) for a, b in tl.runs())
    assert samples / media.SR == pytest.approx(tl.duration, abs=0.001)


def test_groupes_de_mots():
    st = captions.style_of({"template": "karaoke"})
    pg = captions.pages([{**w, "kw": False, "emoji": None} for w in make_words("Un deux trois. Quatre cinq six sept huit neuf")], st)
    assert [len(p["words"]) for p in pg] == [3, 4, 2]
    assert all(a["e"] <= b["s"] + 1e-6 for a, b in zip(pg, pg[1:]))


@pytest.mark.parametrize("name", list(captions.TEMPLATES))
def test_mot_tres_long_reste_dans_l_image(name):
    st = captions.style_of({"template": name, "caption_size": 1.6})
    pg = captions.pages([{"w": "anticonstitutionnellement", "s": 0, "e": 1, "kw": True, "emoji": "🔥"}], st)
    sp = captions.CaptionPainter(st, 1080, 1920).sprite(0, pg[0], 0, True)
    assert sp[:, 0, 3].max() == 0 and sp[:, -1, 3].max() == 0 and sp[..., 3].max() > 200


def face(x, w=0.1, n=100, act=1.0):
    ns = list(range(0, n, 3))
    return {"n": ns, "x": [x] * len(ns), "y": [0.4] * len(ns), "w": w, "h": w * 16 / 9 * 1.2, "act": [act] * len(ns)}


def test_mises_en_page():
    r = Reframer(1920, 1080, 1080, 1920, 25)

    def plan(faces, n=100, **k):
        return [s.layout for s in r.plan({"shots": [{"a": 0, "b": n, "faces": faces}]}, **k)]

    assert plan([face(.5)]) == ["fill"]
    assert plan([]) == ["fit"]
    assert plan([face(.25), face(.75)]) == ["split"]
    assert plan([face(.2), face(.5), face(.8)]) == ["three"]
    assert plan([face(.25, n=300, act=5), face(.75, n=300)], 300) == ["fill"]
    corner = face(.9, w=.07)
    corner["y"] = [.85] * len(corner["y"])
    assert plan([corner]) == ["screen"] and plan([corner], genre="gaming") == ["gameplay"]
    assert plan([face(.5)], layout="split") == ["fill"]


@pytest.mark.parametrize("aspect", list(config.ASPECTS))
@pytest.mark.parametrize("src", [(1920, 1080), (1080, 1920), (640, 480)])
def test_cadrage_toujours_dans_la_source(aspect, src):
    W, H = config.ASPECTS[aspect]
    r = Reframer(*src, W, H, 25)
    for layout in ("auto", "fill", "fit", "split", "three", "four", "screen", "gameplay"):
        for faces in ([], [face(.02)], [face(.1), face(.9)], [face(.1), face(.35), face(.6), face(.95)]):
            for s in r.plan({"shots": [{"a": 0, "b": 100, "faces": faces}]}, layout):
                for p in s.panels:
                    assert (p.cx - p.cw / 2).min() >= -0.01 and (p.cx + p.cw / 2).max() <= src[0] + 0.01
                    assert (p.cy - p.ch / 2).min() >= -0.01 and (p.cy + p.ch / 2).max() <= src[1] + 0.01
                    assert p.cw / p.ch == pytest.approx(p.dst[2] / p.dst[3], rel=0.01)


def test_extrait_d_analyse():
    v = {"count": 100, "shots": [{"a": 0, "b": 40, "faces": [face(.5, n=40)]}, {"a": 40, "b": 100, "faces": []}]}
    c = vision.crop(v, 30, 50)
    assert [(s["a"], s["b"], len(s["faces"])) for s in c["shots"]] == [(0, 10, 1), (10, 50, 0)]
    assert c["shots"][0]["faces"][0]["n"][0] == 0


def test_analyse_locale_prefere_le_passage_fort():
    fort = "Pourquoi 90% des gens échouent avec leur argent ? La vérité, c'est une erreur simple que vous pouvez éviter. " \
           "Mon conseil est de noter chaque dépense pendant 30 jours. Le résultat est incroyable et ça change votre vie."
    faible = "Et donc on va passer à la suite. Il y avait un petit retard hier soir. On a remis les tables dans la salle du fond. " \
             "Ensuite on a fermé les portes et tout le monde est rentré tranquillement."
    a = make_words(faible)
    b = make_words(fort, a[-1]["e"] + 2)
    words = a + b
    r = analyze.find_clips({}, {"words": words}, env(), {"engine": "local", "length": "0-30"}, "t")
    clips, engine = r["clips"], r["engine"]
    assert r["plan"] is None
    assert engine == "local" and clips[0]["i0"] == len(a) and clips[0]["score"] > 70
    assert all(c["score"] < clips[0]["score"] - 15 for c in clips[1:])
    assert not any(analyze.overlap(x, y) > 0.25 for x in clips for y in clips if x is not y)


def test_repli_si_claude_echoue(monkeypatch):
    monkeypatch.setattr(analyze, "claude_available", lambda s: True)

    def boom(*a):
        raise media.MediaError("Panne.")

    monkeypatch.setattr(analyze, "_ask_claude", boom)
    words = make_words("Voici un secret important. " * 12)
    r = analyze.find_clips({}, {"words": words}, env(), {}, "t")
    assert r["clips"] and r["engine"] == "local" and r["warning"].startswith("Panne.")


def test_controle_robot_de_youtube_explique(monkeypatch, tmp_path):
    import yt_dlp

    def refuse(self, url, download=True):
        raise yt_dlp.utils.DownloadError("ERROR: [youtube] x: Sign in to confirm you’re not a bot. Use --cookies")

    monkeypatch.setattr(yt_dlp.YoutubeDL, "extract_info", refuse)
    with pytest.raises(media.MediaError, match="Réglages > Cookies"):
        media.download("https://www.youtube.com/watch?v=x", tmp_path, lambda v: None)
