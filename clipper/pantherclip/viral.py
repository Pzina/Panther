"""Règles tirées de l'étude des TikTok qui ont marché ou échoué (voir ETUDE.md).

Les points suivent le sens et l'ordre de grandeur des écarts mesurés entre vidéos d'un même créateur. Les mesures portent
surtout sur des vidéos en anglais ; les équivalents français en sont la transposition.
"""
from __future__ import annotations

import re
import unicodedata

from .lexicon import FILLERS, norm


def flat(text: str) -> str:
    """Minuscules sans accents ni ponctuation, apostrophes gardées : « Qu'a-t-il dit ? » -> « qu'a t il dit »."""
    t = unicodedata.normalize("NFD", text.lower().replace("’", "'").replace("œ", "oe"))
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w'%€$]+", " ", t).split())


def _r(*parts: str) -> re.Pattern:
    return re.compile(r"\b(?:" + "|".join(parts) + r")(?<=[\w' ])(?!(?<=\w)\w)")


_KIN = (r"(?:femme|mari|mec|copain|copine|mere|pere|maman|papa|fils|fille|frere|soeur|patron|boss|chef|pote|ami|amie|ex|voisin|voisine|prof|coach)")
OTHERS = _r(r"he|she|they|him|her|his|their|them|somebody|someone|this (?:guy|man|woman|kid|girl|boy)|my (?:wife|husband|mom|dad|boss|son|daughter|brother|sister|friend|boyfriend|girlfriend|ex)",
            # « il » et « elle » désignent aussi des choses : on exige un verbe de personne.
            r"(?:il|elle) (?:(?:m'|me |lui |leur |s'est |se |ne |n')|(?:a|avait) (?!un |une |des |ete )|(?:veut|voulait|pense|pensait|croit|croyait|arrive|arrivait"
            r"|regarde|rentre|sort|appelle|pleure|rit|rigole|dit|disait|vient|venait|savait|sait|part|refuse|voit|entend|parle|demande)\b)",
            r"ils|elles|lui|leur",
            rf"(?:mon|ma|son|sa|ton|ta) {_KIN}", r"quelqu'un|ce (?:mec|gars|type|joueur|gamin)|cet (?:homme|enfant)|cette (?:femme|fille|meuf)")
DIALOGUE = _r(r"said|says|told|tells|telling|asked|asks|asking|(?:was|were|is|i'm) like|replied|answered",
              r"(?:m'|t'|l'|lui |leur |nous |vous )(?:a|ai|ont|avait) (?:dit|demande|repondu)|(?:me|te|lui|nous|leur) (?:dit|disent|fait|demande|repond)",
              r"(?:a|ai|ont) (?:dit|demande|repondu)|j'(?:ai|avais) dit|il dit|elle dit")
REVEAL = _r(r"nobody|no one|secrets?|truth|real reason|(?:don't|didn't|doesn't) know|turns out|f(?:i|ou)nd out|what happened|never|couldn't",
            r"personne (?:ne|n'\w+)|secrets?|verite|vraie raison|(?:savais|savait|savaient|sait|savent) pas|en realite|decouvert|ce qui s'est passe|jamais|on (?:vous|nous|te) ment")
QUESTION = re.compile(r"^(?:\S+ ){0,3}(?:why|what|how|who|where|when|which|did you|do you|have you|are you|can you|would you|what if|imagine"
                      r"|pourquoi|comment|qui|quand|combien|est ce que|qu'est ce|savez vous|sais tu|saviez vous|et si|imagin\w+)\b")
CONFLICT = _r(r"wrong|mistakes?|worst|lie[ds]?|lying|fight|mad|angry|fired|sued|stole|scam|banned|refused|arrested|cheat\w*|problem|upset|apologi\w+",
              r"erreurs?|pire|menti|mensonges?|dispute\w*|enerv\w+|colere|vire|vole|arnaque\w*|refus\w*|arrete par|trompe\w*|probleme|s'excuse|excuses|clash\w*|insult\w*")
LOOK = _r(r"wait|hold on|listen|look at (?:this|that)|attends|attendez|ecoute|ecoutez|regarde|regardez")

ANNOUNCE = _r(r"today(?: \S+){0,2} (?:we|i|i'm|we're)|in this video|let's (?:get|go|start|talk|do)|(?:get|getting) ready|(?:we're|i'm) (?:going to|gonna)|come with me|with me|welcome|day in|routine",
              r"aujourd'hui,? (?:on|je|nous|j')|dans cette video|on va (?:parler|voir|commencer|faire|se)|je vais (?:vous|te) (?:parler|montrer|presenter|expliquer)|bienvenue|on se retrouve|petite video|ma routine")
GREETING = re.compile(r"^(?:\S+ ){0,2}(?:hi|hey|hello|good morning|what's up|you guys|bonjour|bonsoir|salut|coucou|hello|yo)\b")
FEELING = _r(r"i feel|feel like|so excited|i wanted to|i've been|my favorite|i'm so|obsessed",
             r"je (?:me sens|suis (?:trop|tellement|super|hyper|si) \w+)|j'avais (?:trop )?envie|je voulais (?:vous|te)|mon prefere|ma preferee")

GOODBYE = _r(r"bye|thank you|thanks for|see you|love you guys|have a (?:great|good|nice)|follow (?:me|for)|subscribe|let me know|link in",
             r"merci (?:a|d'|de|pour|beaucoup|tout)|a (?:bientot|la prochaine|plus|tres vite)|abonn\w+|au revoir|bisous?|likez?|partagez|dites (?:le )?moi (?:en|dans)|en commentaires?|bonne (?:journee|soiree)")
PROMO = _r(r"subscrib\w+|follow me|like button|abonn\w+|likez|pouce (?:bleu|en l'air)")
PROMISE = re.compile(r"(?:wait for it|watch (?:this|what happens)|you'll see|check this out|here's what happened|regardez(?: \S+)?|vous allez voir|tu vas voir|attendez|je vous montre|voila ce qui s'est passe)$")
# Le propos passe à autre chose : ni une fin, ni un milieu de clip.
SHIFT = re.compile(r"^(?:(?:et|bon|bref|voila|donc|alors|so|and|okay|ok|well) )*(?:sinon|bref|(?:on|je) passe a|passons|autre (?:chose|sujet|question)|(?:prochaine|derniere) question"
                   r"|question suivante|rien a voir|au fait|changeons|anyway|moving on|next (?:question|topic|up)|another (?:thing|question|topic)|by the way|speaking of|on a different note)\b")
# Pronom dont on ne sait pas encore de qui il s'agit.
PRONOUN = _r(r"il (?:a|m'a|l'a|est|me|lui)|elle (?:a|m'a|l'a|est|me|lui)|il|elle|he|she|him")
NAMED = _r(rf"(?:mon|ma|son|sa|ton|ta|notre|un|une|le|la|ce|cette) {_KIN}", r"(?:un|une|le|la|ce|cet|cette) (?:mec|gars|type|joueur|joueuse|client|cliente|homme|femme|fille|garcon|medecin|arbitre)",
           r"(?:my|a|this|the|our) (?:wife|husband|mom|dad|boss|son|daughter|brother|sister|friend|boyfriend|girlfriend|ex|guy|man|woman|kid|girl|boy|coach|player|doctor|teacher)")
OPEN_END = {"et", "mais", "parce", "que", "car", "donc", "ou", "and", "but", "because", "so", "or", "the", "le", "la", "un", "une", "de", "to", "of"}

# Points ajoutés ou retirés à l'accroche, avec l'explication montrée dans l'interface.
OPENING = [
    (DIALOGUE, 15, "rapporte un échange, on veut la suite"),
    (REVEAL, 13, "promet une révélation"),
    (QUESTION, 10, "pose une question"),
    (OTHERS, 8, "met en scène quelqu'un"),
    (CONFLICT, 5, "installe un problème ou un conflit"),
    (LOOK, 4, "capte l'attention"),
    (ANNOUNCE, -15, "annonce le programme au lieu d'entrer dans le sujet"),
    (GREETING, -12, "commence par une salutation"),
    (FEELING, -10, "parle d'un ressenti avant de donner une raison de rester"),
]


def opening(text: str) -> tuple[int, list[str]]:
    """Points et raisons pour les premiers mots d'un passage."""
    t, points, why = " ".join(flat(text).split()[:16]), 0, []
    for pattern, value, label in OPENING:
        if pattern.search(t):
            points += value
            why.append(label)
    return points, why


def orphan(text: str, before: str) -> bool:
    """Le passage démarre-t-il au milieu d'une histoire ? « Il a raccroché », alors que la phrase d'avant parlait déjà de lui."""
    t, prev = flat(text), flat(before)
    who = PRONOUN.search(t)
    if not who or re.match(r"il (?:y|faut|fallait|faudra|s'agit|suffit|pleut)\b", t[who.start():]):
        return False
    named = NAMED.search(t)
    proper = re.search(r"\S[ \u00a0]+[A-ZÉÈ][a-zéèêëïôç]{2,}", text)  # un nom propre ailleurs qu'en tête de phrase
    return not (named and named.start() < who.start()) and not proper and bool(OTHERS.search(prev) or NAMED.search(prev) or PRONOUN.search(prev))


def ending(text: str) -> tuple[int, list[str]]:
    """Points et raisons pour la dernière phrase d'un passage."""
    t = flat(text)
    if SHIFT.search(t):
        return -16, ["déborde sur le sujet suivant"]
    if GOODBYE.search(t):
        return -16, ["finit sur un au revoir ou un appel à s'abonner"]
    if PROMISE.search(t):
        return -14, ["s'arrête avant le moment annoncé"]
    if "?" in text[-3:]:
        return 8, ["finit sur une question, qui fait réagir"]
    if t.rsplit(" ", 1)[-1] in OPEN_END:
        return -8, ["s'arrête au milieu d'une phrase"]
    return 0, []


# --- Mots d'élan (« bon, alors, so, okay… ») : la première seconde doit déjà porter le propos.

_EMPTY = FILLERS | {"bah", "ben", "bref", "okay", "ok", "alright"}
_WARMUP = _EMPTY | {"bon", "alors", "donc", "et", "well", "so", "and", "anyway"}
_SUBJECT = set("je j' tu il elle on nous vous ils elles c'est ce le la les un une mon ma mes i i'm i've you he she we they it the my this there".split())


def warmup(words: list[dict], i0: int, i1: int) -> int:
    """Premier mot utile du clip : saute les mots d'élan, jamais une tournure (« alors que », « so many », « et si »)."""
    i = i0
    while i < min(i0 + 5, i1 - 6):
        w, n = words[i]["w"].replace("\u00a0", ""), norm(words[i]["w"])
        nxt = flat(words[i + 1]["w"]).split()
        starts = bool(nxt) and (nxt[0] in _SUBJECT or nxt[0][:2] == "j'" or nxt[0] in _WARMUP)
        if n in _EMPTY or n in _WARMUP and (w[-1:] in ",…." or starts):
            i += 1
        elif n == "du" and flat(words[i + 1]["w"]) == "coup":
            i += 2
        else:
            break
    return i


def trimmed(sents: list[dict], a: int, b: int, lo: float) -> tuple[int, int]:
    """Retire les salutations du début et les au revoir de la fin, tant que le clip garde sa durée minimale."""
    long_enough = lambda x, y: y > x and sents[y]["e"] - sents[x]["s"] >= lo
    while long_enough(a + 1, b) and (GREETING.search(flat(sents[a]["text"])) or ANNOUNCE.search(flat(sents[a]["text"]))) and opening(sents[a]["text"])[0] < 0:
        a += 1
    while long_enough(a, b - 1) and ending(sents[b]["text"])[0] <= -14:
        b -= 1
    return a, b


def spaced(cues: dict[int, str], words: list[dict], gap: float = 8.0) -> dict[int, str]:
    """Peu d'emojis : un toutes les huit secondes au plus."""
    out, last = {}, -gap
    for i in sorted(cues):
        if words[i]["s"] - last >= gap:
            out[i], last = cues[i], words[i]["s"]
    return out
