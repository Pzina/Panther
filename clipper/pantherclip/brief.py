"""Consignes libres de l'utilisateur, traduites en réglages de montage.

Sans consigne, aucun plan n'est créé et le format de base s'applique tel quel. Avec Claude, tout le texte est
interprété ; sinon, des règles simples reconnaissent les demandes courantes en français et en anglais.
"""
from __future__ import annotations

import re
import unicodedata

from .options import CHOICES, COLORS, NUMBERS, clean_settings

LANGS = {"fr": "français", "en": "anglais", "es": "espagnol", "de": "allemand", "it": "italien", "pt": "portugais", "ar": "arabe", "nl": "néerlandais"}
_LANG_RE = {"fr": r"french|francais\w*", "en": r"english|anglais\w*", "es": r"spanish|espagnol\w*", "de": r"german|allemand\w*",
            "it": r"italian|italien\w*", "pt": r"portuguese|portugais\w*", "ar": r"arabic|arabe\w*", "nl": r"dutch|neerlandais\w*"}
_COLORS = {"jaune": "#FFE600", "yellow": "#FFE600", "rouge": "#FF3B30", "red": "#FF3B30", "vert": "#04F827", "verte": "#04F827",
           "green": "#04F827", "bleu": "#2F8CFF", "bleue": "#2F8CFF", "blue": "#2F8CFF", "blanc": "#FFFFFF", "blanche": "#FFFFFF",
           "white": "#FFFFFF", "orange": "#FF8A00", "rose": "#FF5CA8", "pink": "#FF5CA8", "violet": "#7A3CFF", "violette": "#7A3CFF", "purple": "#7A3CFF"}
SWITCHES = {"emojis": "emojis", "captions": "sous-titres", "keywords": "mots-clés en couleur", "hook_on": "titre d'accroche",
            "auto_zoom": "zooms", "logo": "logo"}


def empty() -> dict:
    return {"settings": {}, "length": None, "count": 0, "language": None, "action": False, "applied": [], "ignored": []}


def _plain(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower().replace("’", "'"))
    return "".join(c for c in s if not unicodedata.combining(c)).replace("–", "-").replace("—", "-")


# ------------------------------------------------------------------------------- règles locales

_NEG = (r"\b(?:pas|sans|aucune?s?|ni|jamais|zero|enleve\w*|retire\w*|supprime\w*|desactive\w*|evite\w*|"
        r"no|not|don't|dont|never|without|remove|disable|avoid)\b")
_KEEP = r"\b(?:garde\w*|conserve\w*|laisse\w*|keep|leave)\b"
_TOPICS = [
    ("emojis", r"\bemojis?\b|\bemoticones?\b|\bsmileys?\b"),
    ("keywords", r"\bmots?[- ]cles?\b|\bkeywords?\b"),
    ("hook_on", r"\baccroches?\b|(?<!sous-)(?<!sous )\btitres?\b|\bhook (?:text|title)\b|\bheadlines?\b"),
    ("auto_zoom", r"\bzooms?\b"),
    ("logo", r"\blogos?\b|\bwatermarks?\b|\bfiligranes?\b"),
    ("captions", r"\bsous[- ]titres?\b|\bsubtitles?\b|\bcaptions?\b"),
]
_LINK = (r"(?:[\s']|\b(?:de|d|des|du|les?|la|l|un|une|tous|toutes|all|any|the|use|using|add|mets?|mettre|ajoute[rz]?|utilise[rz]?|affiche[rz]?|"
         r"show|et|ou|ni|and|or|nor|emojis?|zooms?|logos?|sous-titres|titres?|accroches?|mots-cles|captions?|subtitles?|texte)\b)*")
_ACTION = (r"\bdunks?\b|\bclutch\b|\bnba\b|\bbasket\w*|\bhighlights?\b|\btemps forts?\b|\bactions? (?:de jeu|spectaculaires?|fortes?)\b|"
           r"\bblocks?\b|\bplays?\b|\bgoals?\b|\bfootball\b|\bexciting action\b|\bgame[- ]changing\b")


_LIMITS = [
    (r"\b(?:approved|authorized) (?:sources?|footage)\b|\bsources? (?:approuvee?s?|autorisee?s?)\b", "Sources autorisées : l'outil n'utilise que la vidéo que vous importez"),
    (r"\bcommentary\b|\bvoix[- ]off\b|\bvoice[- ]?over\b", "Commentaire parlé : l'outil n'ajoute pas de voix, seulement des textes"),
    (r"\bmusi(?:que|c)\b|\beffets? sonores?\b|\bsound effects?\b", "Musique et effets sonores : non disponibles"),
]


def _segments(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        line = re.sub(r"^\s*(?:[-*•>#]+|\d+[.)])\s+", "", line).strip()
        if not re.search(r"\w", line) or re.fullmatch(r"\*\*[^*]+\*\*:?|[A-ZÀ-Ý0-9 '’&/-]{4,}:?", line) or line.rstrip("* ").endswith(":"):
            continue  # titres et séparateurs
        out += [s.strip(" *") for s in re.split(r"(?<=[.!?])\s+|\s*;\s*", line) if re.search(r"\w", s)]
    return out


def _parts(seg: str) -> list[str]:
    """« pas d'emojis mais des sous-titres jaunes » : deux demandes de sens opposé."""
    return [p for p in re.split(r"\s*,\s*|\s+(?:mais|but|puis|then)\s+|\s+(?:et|and)\s+(?=(?:des|avec|with|garde\w*|keep|mets?|ajoute\w*|affiche\w*)\b)", seg) if p.strip()]


def _seconds(t: str) -> list[float] | None:
    unit = r"\s*(?:s|sec|secs|secondes?|seconds?)\b"
    minute = r"\s*(?:min|mn|minutes?)\b"
    t = re.sub(r"(\d+)" + minute + r"(?:\s*(\d+))?", lambda m: f"{int(m[1]) * 60 + int(m[2] or 0)} s", t)
    # « pas de clips de plus de 45 s » fixe un maximum, « pas moins de 15 s » un minimum.
    if re.search(_NEG, t):
        t = re.sub(r"\b(plus de|over|more than|longer than|moins de|under|less than|shorter than)\b",
                   lambda m: "moins de" if m[1] in ("plus de", "over", "more than", "longer than") else "plus de", t)
    if m := re.search(r"(\d+)(?:" + unit + r")?\s*(?:-|a|to|et|and)\s*(\d+)" + unit, t):
        lo, hi = float(m[1]), float(m[2])
    elif m := re.search(r"(?:moins de|max\w*|under|less than|up to|jusqu'a)\s*(\d+)" + unit + r"|(\d+)" + unit + r"\s*max", t):
        hi = float(m[1] or m[2])
        lo = hi * 0.4
    elif m := re.search(r"(?:plus de|au moins|minimum|over|more than|at least)\s*(\d+)" + unit, t):
        lo, hi = float(m[1]), float(m[1]) * 2
    elif m := re.search(r"(\d+)" + unit, t):
        lo, hi = float(m[1]) * 0.75, float(m[1]) * 1.2
    else:
        return None
    return bounds(lo, hi)


def bounds(lo: float, hi: float) -> list[float] | None:
    lo, hi = max(5.0, min(lo, hi)), min(300.0, max(lo, hi))
    return [round(lo, 1), round(hi, 1)] if hi - lo >= 3 else [round(max(5.0, hi - 5), 1), round(hi + 3, 1)]


def _rule(t: str, plan: dict) -> bool:
    """Applique une demande élémentaire ; renvoie False si elle n'est pas reconnue."""
    st, known = plan["settings"], False
    negated, keep, cutting = re.search(_NEG, t), re.search(_KEEP, t), re.search(r"\b(?:coupe[rz]?|cut)\b", t)
    if re.search(r"\b(?:pas trop|not too)\b", t):
        return False  # une question de dosage, que des règles ne savent pas traiter

    if re.search(_ACTION, t) and not negated:
        plan["action"] = known = True
    opening = r"\b(?:start|open|begin|hook|commence\w*|demarre\w*|debute\w*|ouvre\w*)\b"
    if re.search(opening + r".*\b(?:action|plays?|moments?|strong\w*|forte?s?|best|meilleure?s?|exciting|intense|dunk|climax)\b", t) and not negated:
        st["cold_open"] = known = True
    elif re.search(r"\b(?:first|premieres?)\b.*\b(?:fort\w*|strong\w*|choc|percut\w*|captiv\w*|accroch\w*|intenses?|impact\w*)\b", t) and not negated:
        st["cold_open"] = known = True
    elif re.search(opening + r"|\b(?:first|premieres?)\b", t) and re.search(r"\d", t):
        return known  # « les 3 premières secondes » n'est pas une durée de clip

    speed = r"\b(?:rapides?|fast|quick|dynamiques?|nerveux|soutenue?|energi\w+|high[- ]energy|punchy|serres?)\b"
    if re.search(r"\b(?:cuts?|coupes?|montages?|rythmes?|pacing|pace|transitions?|edits?|cadence)\b", t) and re.search(speed, t) and not negated \
            or re.search(r"\bhigh[- ]energy\b", t):
        st["pace"], known = "rapide", True
    if re.search(r"\b(?:long(?:ue)?s? intros?|temps morts?|longueurs?|unnecessary filler|dead air|blabla)\b", t) and negated:
        st["pace"], known = "rapide", True
    if re.search(r"\b(?:rythme|montage|pace|pacing)\b.*\b(?:lent|calme|pose|slow|calm)\b", t):
        st.update(pace="normal", remove_pauses=False, auto_zoom=False)
        known = True
    if re.search(r"\b(?:silences?|pauses?|blancs)\b", t) and (negated or keep or cutting):
        st["remove_pauses"], known = not keep, True
    if re.search(r"\b(?:euh|heu|hesitations?|fillers?|tics de langage)\b", t) and (negated or keep or cutting):
        st["remove_fillers"], known = not keep, True

    if not negated:
        for code, names in _LANG_RE.items():
            if re.search(rf"\b(?:en|in)\s+(?:{names})\b", t) or re.search(
                    rf"\b(?:{names})\s+(?:captions?|subtitles?|content)\b|\b(?:sous[- ]titres?|textes?|titres?|legendes?|contenus?)\s+(?:{names})\b", t):
                plan["language"], known = code, True

    color = next((c for n, c in _COLORS.items() if re.search(rf"\b{n}s?\b", t)), None) or next(iter(re.findall(r"#[0-9a-f]{6}\b", t)), None)
    hook = re.search(_TOPICS[2][1], t)
    if color and not negated:
        if hook:
            style = {"#FFFFFF": "blanc", "#FFE600": "jaune", "#FF3B30": "rouge"}.get(color)
            if style:
                st["hook_style"], known = style, True
        elif re.search(r"\bmots?\b|\bwords?\b|surlign\w*|highlight\w*", t):
            st["highlight_color"], known = color, True
        elif re.search(_TOPICS[5][1] + r"|\btextes?\b", t):
            st["caption_color"], known = color, True
    if hook and re.search(r"\bnoire?\b|\bblack\b", t) and not negated:
        st["hook_style"], known = "noir", True

    for key, pattern in _TOPICS:
        m = re.search(pattern, t)
        if not m:
            continue
        neg = [n.end() for n in re.finditer(_NEG, t[:m.start()])]
        if neg:
            # « sans fautes dans les sous-titres » ne demande pas de les retirer : la négation doit porter sur le mot.
            if re.fullmatch(_LINK, t[neg[0]:m.start()]):
                st[key], known = False, True
        elif key not in ("captions", "hook_on") or re.search(r"\b(?:ajoute\w*|mets?|mettre|avec|affiche\w*|add|with|use|show)\b", t):
            st[key], known = True, True

    if re.search(_TOPICS[5][1] + r"|\btextes?\b", t) and not negated:
        for pattern, key, value in ((r"\b(?:gros|grosses?|grands?|big|bigger|large)\b", "caption_size", 1.25), (r"\b(?:petite?s?|small|smaller|discrets?)\b", "caption_size", 0.8),
                                    (r"\b(?:en haut|at the top)\b", "caption_y", 0.22), (r"\b(?:au milieu|au centre|centres?|centered|in the middle)\b", "caption_y", 0.5),
                                    (r"\b(?:en bas|at the bottom)\b", "caption_y", 0.8)):
            if re.search(pattern, t):
                st[key], known = value, True
        for tid in CHOICES["template"]:
            if tid != "motamot" and re.search(rf"\b(?:style|modele|template)\b.*\b{tid}\b", t):
                st["template"], known = tid, True
    if re.search(r"\b(?:un mot a la fois|mot (?:par|a) mot|one word at a time|word by word)\b", t):
        st["template"], known = "motamot", True

    for pattern, key, value in ((r"\bcarre\b|\bsquare\b|\b1:1\b", "aspect", "1:1"), (r"\b9:16\b|\bvertica(?:l|le|ux)\b", "aspect", "9:16"), (r"\b4:5\b", "aspect", "4:5"),
                                (r"\b16:9\b|\bhorizonta(?:l|le|ux)\b|\bpaysage\b|\blandscape\b", "aspect", "16:9"),
                                (r"\becran partage\b|\bsplit[- ]screen\b", "layout", "split"), (r"\bplein (?:cadre|ecran)\b|\bfull[- ]screen\b", "layout", "fill"),
                                (r"\bfond floue?\b|\bimage entiere\b|\bblurred background\b", "layout", "fit")):
        if re.search(pattern, t) and not negated:
            st[key], known = value, True

    if m := re.search(r"\b(\d{1,2})\s+(?:clips?|videos?|extraits?)\b", t):
        plan["count"], known = min(40, max(1, int(m[1]))), True
    if (sec := re.search(r"(\d+)\s*(?:s|sec|secondes?|seconds?)\b", t)) and hook:
        st["hook_seconds"], known = float(sec[1]), True
    elif re.search(r"\b(?:clips?|videos?|extraits?|durees?|durent|durer|longueur|long|last|length|moins de|under|maximum|max)\b", t) and (length := _seconds(t)):
        plan["length"], known = length, True
    return known


def parse_local(text: str) -> dict:
    plan = empty()
    for seg in _segments(text):
        # Une phrase entière d'abord comprise en partie est considérée comme prise en compte.
        if not any([_rule(_plain(p), plan) for p in _parts(seg)]):
            if not any(re.search(p, _plain(seg)) for p, _ in _LIMITS):
                plan["ignored"].append(seg[:160])
    plan["ignored"] += [message for pattern, message in _LIMITS if re.search(pattern, _plain(text))]
    plan["settings"] = clean_settings(plan["settings"])
    return finish(plan)


# ------------------------------------------------------------------------------- lecture par Claude

SYSTEM = """Tu traduis les consignes de montage d'un utilisateur en réglages d'un logiciel de clips courts. \
Ne renseigne que ce que les consignes demandent réellement : tout le reste garde le format de base du logiciel.

Réglages (nom : valeurs) :
- emojis, captions (sous-titres), keywords (mots-clés en couleur), hook_on (titre d'accroche affiché en haut), auto_zoom, logo, \
remove_pauses, remove_fillers (« euh ») : oui / non
- cold_open : oui pour ouvrir le clip sur 2 à 3 secondes de son moment le plus fort avant de le dérouler
- pace : normal / rapide (coupes plus serrées, zooms plus fréquents)
%s
- caption_color, highlight_color (mot prononcé) : #RRGGBB
- caption_size : 0.5 à 2 (1 = normal) ; caption_y : 0.05 (haut) à 0.95 (bas) ; max_words : 1 à 10 mots affichés ; hook_seconds : secondes, 0 = tout le clip

Le logiciel ne sait que découper, recadrer, sous-titrer, traduire les sous-titres et écrire titres, accroches et légendes à partir de la \
transcription et du volume sonore. Il ne voit pas les images, ne crée ni voix off, ni musique, ni effets sonores, et n'ajoute \
aucune autre source vidéo."""


def ask_plan(settings: dict, text: str, call) -> dict:
    from typing import List, Literal

    from pydantic import BaseModel, Field

    names = ("emojis", "captions", "keywords", "hook_on", "auto_zoom", "logo", "remove_pauses", "remove_fillers", "cold_open",
             *CHOICES, *COLORS, "caption_size", "caption_y", "max_words", "hook_seconds")

    class Setting(BaseModel):
        name: Literal[names]
        value: str

    class Plan(BaseModel):
        settings: List[Setting]
        min_seconds: int = Field(description="durée minimale d'un clip, 0 si non précisée")
        max_seconds: int = Field(description="durée maximale d'un clip, 0 si non précisée")
        count: int = Field(description="nombre de clips, 0 si non précisé")
        language: Literal["", *LANGS] = Field(description="langue exigée pour les sous-titres et textes, vide si non précisée")
        action: bool = Field(description="vrai si l'intérêt vient de l'action à l'image (sport, jeu) plutôt que du propos")
        editorial: List[str] = Field(description="consignes qui guident le choix des passages ou la rédaction, chacune résumée en français en moins de 12 mots")
        unsupported: List[str] = Field(description="demandes que le logiciel ne peut pas satisfaire, résumées en français avec la raison, en moins de 20 mots")

    choices = "\n".join(f"- {k} : {' / '.join(v)}" for k, v in CHOICES.items() if k != "pace")
    r = call(settings, SYSTEM % choices, f"<consignes>\n{text}\n</consignes>", Plan, "low")
    plan, raw = empty(), {}
    for s in r.settings:
        v = s.value.strip()
        if s.name in CHOICES or s.name in COLORS:
            raw[s.name] = v
        elif s.name in NUMBERS:
            raw[s.name] = v.replace(",", ".")
        else:
            raw[s.name] = _plain(v) in ("oui", "true", "yes", "1", "vrai")
    plan["settings"] = {k: v for k, v in clean_settings(raw).items() if v is not None}
    if r.max_seconds or r.min_seconds:
        plan["length"] = bounds(r.min_seconds or r.max_seconds * 0.4, r.max_seconds or r.min_seconds * 2)
    plan.update(count=min(40, max(0, r.count)), language=r.language or None, action=r.action, ignored=[u[:200] for u in r.unsupported[:12]])
    return finish(plan, [e[:160] for e in r.editorial[:12]])


# ------------------------------------------------------------------------------- compte rendu

def finish(plan: dict, extra: list[str] = ()) -> dict:
    """Liste lisible de ce qui sera réellement appliqué, déduite des réglages et non du texte."""
    st, out = plan["settings"], []
    for k, label in SWITCHES.items():
        if k in st:
            out.append(f"{'Avec' if st[k] else 'Sans'} {label}")
    if st.get("cold_open"):
        out.append("Ouverture sur le moment le plus fort")
    if st.get("pace") == "rapide":
        out.append("Montage rapide, coupes serrées")
    for k, label in (("remove_pauses", "Silences"), ("remove_fillers", "Hésitations (« euh »)")):
        if k in st:
            out.append(f"{label} {'supprimés' if k == 'remove_pauses' else 'supprimées'}" if st[k] else f"{label} {'conservés' if k == 'remove_pauses' else 'conservées'}")
    for k, label in (("aspect", "Format"), ("layout", "Disposition"), ("template", "Style de sous-titres"), ("hook_style", "Style d'accroche"),
                     ("caption_color", "Couleur des sous-titres"), ("highlight_color", "Couleur du mot prononcé")):
        if st.get(k):
            out.append(f"{label} : {st[k]}")
    if "caption_size" in st:
        out.append(f"Taille des sous-titres : {round(st['caption_size'] * 100)} %")
    if st.get("caption_y") is not None:
        out.append(f"Sous-titres {'en haut' if st['caption_y'] < 0.4 else 'au milieu' if st['caption_y'] < 0.62 else 'en bas'}")
    if st.get("max_words"):
        out.append(f"{int(st['max_words'])} mot(s) affiché(s) à la fois")
    if "hook_seconds" in st:
        out.append(f"Accroche affichée {int(st['hook_seconds'])} s" if st["hook_seconds"] else "Accroche affichée tout le clip")
    if plan["length"]:
        out.append(f"Clips de {plan['length'][0]:.0f} à {plan['length'][1]:.0f} s")
    if plan["count"]:
        out.append(f"{plan['count']} clip(s) demandé(s)")
    if plan["action"]:
        out.append("Priorité aux moments d'action, repérés par le commentaire et l'intensité du son")
    if plan["language"]:
        out.append(f"Textes en {LANGS[plan['language']]}")
    plan["applied"] = out + list(extra)
    return plan
