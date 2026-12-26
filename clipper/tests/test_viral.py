"""Règles issues de l'étude : ouverture, fin, titre, rythme."""
import numpy as np
import pytest

from pantherclip import analyze, config, render, viral
from pantherclip.media import Info
from tests.test_core import make_words

INFO = Info(120.0, 1280, 720, "25", True, "bt709")


@pytest.mark.parametrize("bon, faible", [
    ("Il m'a dit que je ne travaillerais plus jamais ici", "Bonjour à tous et bienvenue sur la chaîne"),
    ("Pourquoi personne ne parle de cette erreur ?", "Aujourd'hui on va parler de mon organisation"),
    ("Ma mère a découvert ce que je faisais la nuit", "Je suis trop contente de vous retrouver ici"),
    ("She told me the truth about my boss", "Hey guys, today we're going to talk about mornings"),
])
def test_ouverture(bon, faible):
    assert viral.opening(bon)[0] >= 10 and viral.opening(faible)[0] <= -10


def test_il_impersonnel_n_est_pas_quelqu_un():
    for t in ("il faut noter chaque dépense", "il y a trois étapes", "ce tableau, il montre la structure", "il est important de dormir"):
        assert not viral.OTHERS.search(viral.flat(t)), t
    for t in ("il m'a regardé", "elle voulait partir", "mon patron arrive", "ils sont rentrés"):
        assert viral.OTHERS.search(viral.flat(t)), t


def test_fin():
    assert viral.ending("Et toi, tu aurais fait quoi ?")[0] > 0
    for t in ("Merci à tous et à bientôt !", "Abonnez-vous.", "Et là, vous allez voir.", "Wait for it.", "Thanks for watching, bye.", "je suis parti parce que"):
        assert viral.ending(t)[0] < 0, t
    assert viral.ending("Il n'est jamais revenu.")[0] == 0


@pytest.mark.parametrize("texte, premier", [
    ("Bon, alors, euh il m'a appelé hier soir vers minuit", "il"), ("Du coup il a tout quitté pour partir vivre là-bas", "il"),
    ("So the coach walked in and said nothing at all", "the"), ("Alors que tout allait bien il est parti sans rien dire", "Alors"),
    ("So many people get this wrong every single day here", "So"), ("Et si vous aviez tort depuis le début sur ce point", "Et"),
    ("Bon anniversaire à toi mon ami de toujours et de partout", "Bon"),
])
def test_mots_d_elan(texte, premier):
    w = make_words(texte)
    assert w[viral.warmup(w, 0, len(w) - 1)]["w"] == premier


def test_salutations_et_au_revoir_retires_si_le_clip_reste_assez_long():
    from pantherclip.transcribe import sentences
    s = sentences(make_words("Bonjour à tous et bienvenue ici. Il m'a volé ma voiture hier soir. Je l'ai retrouvée devant chez lui. Merci à tous et à bientôt."))
    assert viral.trimmed(s, 0, 3, 2) == (1, 2)
    assert viral.trimmed(s, 0, 3, s[3]["e"] - s[0]["s"]) == (0, 3)


def test_claude_clip_nettoye_et_peu_d_emojis(monkeypatch):
    words = make_words("Bonjour à tous et bienvenue ici. Bon, alors il m'a volé ma voiture hier soir avec mon argent dedans. "
                       + "Mon argent était dans la voiture avec mon argent de poche. " * 5 + "Je l'ai retrouvée devant chez lui. Merci à tous et à bientôt.")

    def fake(settings, system, prompt, schema, effort):
        grade = {f"{k}{x}": (50 if not x else "ok") for k in analyze.CRITERIA for x in ("", "_why")}
        return schema(clips=[dict(start=0, end=8, title="T", hook_text="H", description="d", hashtags=[], keywords=[],
                                  emojis=[{"word": "argent", "emoji": "💰"}] * 9, **grade)])

    monkeypatch.setattr(analyze, "claude_available", lambda s: True)
    monkeypatch.setattr(analyze, "_call", fake)
    c = analyze.find_clips({}, {"words": words}, np.full(4000, 0.1), {"length": "0-30"}, "t")["clips"][0]
    said = " ".join(w["w"] for w in words[c["i0"]:c["i1"] + 1])
    assert said.startswith("il m'a volé") and said.endswith("devant chez lui.") and c["s"] == words[c["i0"]]["s"]
    times = [words[i]["s"] for i in c["emojis"]]
    assert times and all(b - a >= 8 for a, b in zip(times, times[1:]))


def test_titre_local_precis_sans_la_chute():
    texte = ("Bon, alors il m'a dit que ma voiture avait disparu pendant la nuit. J'ai appelé tout le monde. Personne ne savait rien du tout. "
             "On a cherché partout pendant trois heures. En fait elle était dans mon garage.")
    c = analyze.find_clips({}, {"words": make_words(texte)}, np.full(4000, 0.1), {"engine": "local", "length": "0-30", "count": 1}, "t")["clips"][0]
    assert c["hook"] == "Il m'a dit que ma voiture avait disparu pendant la nuit"


def _tl(words, env, i0, i1, **st):
    clip = {"i0": i0, "i1": i1, "settings": {**config.CLIP_DEFAULTS, "logo": False, **st}, "edits": {}, "keywords": [], "emojis": {}}
    return clip, render.make_timeline({"words": words}, clip, env, INFO)


def test_le_clip_ne_mord_pas_sur_les_mots_voisins():
    w = make_words("un deux trois quatre cinq six")
    _, tl = _tl(w, np.full(2400, 0.1), 2, 3)
    assert tl.start >= w[1]["e"] - 0.05 and tl.start + tl.count / tl.fps <= w[4]["s"] + 0.05


def test_pas_de_morceau_trop_court():
    w = [{"w": t, "s": s, "e": e} for t, s, e in (("avant", 1, 2), ("non", 2.6, 2.75), ("après", 3.6, 4.6), ("fin.", 4.7, 5.5))]
    env = np.zeros(2400)
    for x in w:
        env[int(x["s"] * 20):int(x["e"] * 20) + 1] = 0.2
    _, tl = _tl(w, env, 0, 3)
    runs = [(b - a) / tl.fps for a, b in tl.runs()]
    assert len(runs) == 2 and min(runs) >= render.MIN_RUN


@pytest.mark.parametrize("pace, most", [("normal", 5.6), ("rapide", 3.6)])
def test_image_jamais_figee_longtemps(pace, most):
    w = make_words("mot " * 60)  # une seule phrase, sans ponctuation
    clip, _ = _tl(w, np.full(2400, 0.1), 0, 59, pace=pace)
    c = render.Composer(INFO, clip, {"words": w}, np.full(2400, 0.1), None)
    moves = np.nonzero(np.abs(np.diff(c.zoom)) > 0.004)[0] / c.tl.fps
    marks = [0.0] + [float(x) for n, x in enumerate(moves) if not n or x - moves[n - 1] > 0.3] + [c.tl.duration]
    gaps = np.diff(marks)
    assert gaps.max() <= most + 0.3 and gaps[1:-1].min() > 1


EPISODE = ("Bonjour à tous et bienvenue dans ce nouvel épisode.", "Aujourd'hui on va parler de plein de choses très intéressantes avec mon invité.",
           "Installez-vous bien, prenez un café.", "Alors, euh, mon patron m'a appelé un dimanche soir à vingt-trois heures.", "Il m'a dit : demain tu ne viens pas.",
           "J'ai demandé pourquoi et il a raccroché.", "Le lendemain j'arrive quand même et mon badge ne marche plus.", "Personne ne savait ce qui s'était passé.",
           "En fait il avait vendu l'entreprise dans la nuit sans prévenir qui que ce soit.", "Voilà, sinon on a aussi refait le studio, c'est joli.",
           "La peinture est bleue et les chaises sont confortables.", "On a mis du temps mais bon c'est comme ça.", "Le micro est un peu plus haut que la dernière fois.",
           "Merci à tous d'avoir écouté cet épisode.", "Abonnez-vous et à la semaine prochaine.")


def test_l_histoire_entiere_et_rien_d_autre():
    words, t = [], 1.0
    for x in EPISODE:
        words += make_words(x, t, 0.28, 0.05)
        t = words[-1]["e"] + 0.5
    c = analyze.find_clips({}, {"words": words}, np.full(4000, 0.1), {"engine": "local", "count": 2}, "t")["clips"][0]
    said = " ".join(w["w"] for w in words[c["i0"]:c["i1"] + 1])
    assert said.startswith("mon patron m'a appelé") and said.endswith("qui que ce soit.")
    assert "vendu" not in c["hook"]


def test_debut_au_milieu_d_une_histoire():
    assert viral.orphan("J'ai demandé pourquoi et il a raccroché.", "Mon patron m'a appelé.")
    assert viral.orphan("She walked out.", "My boss came in.")
    assert not viral.orphan("Mon patron est venu et il a crié.", "Ma femme dormait.")
    assert not viral.orphan("Il faut dormir plus.", "Mon patron m'a appelé.")
    assert not viral.orphan("Il a tout perdu.", "La météo est belle.")


def test_debut_coupe_et_appel_a_s_abonner():
    from pantherclip.transcribe import sentences
    suite = "On a trouvé la porte du fond hier soir. Il y avait un garde juste devant."
    def notes(first):
        words = make_words("Rien de spécial ici") + make_words(first + " " + suite, 5)
        s = sentences(words)
        return analyze.LocalScorer(words, s, np.full(4000, 0.1)).score(1, len(s) - 1, 20)
    propre, coupe, promo = notes("Le mur est trop haut."), notes("le mur est trop haut."), notes("Pensez à vous abonner.")
    assert coupe[0]["hook"] < propre[0]["hook"] and "au milieu d'une phrase" in coupe[1]["hook"].lower()
    assert promo[0]["flow"] < propre[0]["flow"]


def test_titre_ni_vide_ni_reduit_a_un_mot():
    texte = "Okay. What about this? Can I steal this car from the parking lot? He told me the police never come here. We run. Then it all goes wrong."
    c = analyze.find_clips({}, {"words": make_words(texte), "language": "en"}, np.full(4000, 0.1), {"engine": "local", "length": "0-30", "count": 1}, "t")["clips"][0]
    assert len(c["title"].split()) >= 6 and "goes wrong" not in c["title"]
