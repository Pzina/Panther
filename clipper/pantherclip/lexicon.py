"""Petits lexiques français/anglais pour l'analyse locale, les mots-clés et les emojis."""
from __future__ import annotations

import re
import unicodedata


def norm(word: str) -> str:
    """Minuscules, sans accents ni ponctuation de bord ; « l'argent » devient « argent »."""
    w = unicodedata.normalize("NFD", word.lower().replace("’", "'"))
    w = "".join(c for c in w if not unicodedata.combining(c)).replace("œ", "oe")
    w = re.sub(r"^[^\w]+|[^\w%€$]+$", "", w)
    return re.sub(r"^(?:[ldjmtscn]|qu|jusqu|lorsqu|puisqu)'", "", w)


def _set(s: str) -> set[str]:
    return set(s.split())


FILLERS = _set("euh heu euuh euhh hum hmm mmh mhm um uh uhm umm uhh erm")

STOP = _set("""
a ai aie ait alors as au aucun aussi autre aux avait avant avec avez avoir avons bah ben bien bon c ca car ce cela ces
cet cette ceux chaque chez comme comment d dans de des deux dire dit dois doit donc du elle elles en encore entre es est
et etaient etait etant ete etre eu faire fais fait faut font hein ici il ils j je juste l la le les leur leurs lui m ma
mais me meme mes moi mon n ne ni non nos notre nous on ont ou oui par parce pas peu peut peux plus pour pourquoi pouvait
qu quand que quel quelle quelles quels qui quoi sa sans se sera ses si son sont sur t ta te tes toi ton tous tout toute
toutes tres tu un une va vais voila vont vos votre vous vraiment apres depuis pendant contre sous vers chez moins beaucoup assez trop aujourd'hui aujourd hui maintenant deja souvent
deux trois quatre cinq sept huit neuf cent mille aller alle avoir falloir vouloir veut veulent vont etait ete y chose choses truc trucs
a about all also am an and any are as at be been but by can could did do does doing don for from get go going got had has
have he her here him his how i if in into is it its just know like me more most my no not now of on one only or our out
over people really right say she so some than that the their them then there these they thing things think this those to
too up us very want was way we well were what when where which who why will with would yeah yes you your
gonna wanna gotta kinda cuz okay ok alright hey guys oh gosh yep nope maybe literally actually basically
""")

# Mots courants qui, avec une majuscule, ouvrent une phrase. « I » en porte toujours une et ne renseigne pas.
STARTERS = (STOP | _set("wait look listen wow please never hopefully so attends attendez regarde regardez ecoute voila")) - {"i", "i'm"}

# Début de phrase qui dépend de ce qui précède : mauvais point d'entrée pour un clip.
DANGLING = _set("""et mais donc alors car or puis ensuite enfin du ainsi ca cela celui celle lui elle il ils elles
and but so then because he she they it which that also""")

EMOTION = _set("""
incroyable fou folle dingue choc choque peur terrible horrible genial adore deteste hais aime amour colere triste
heureux heureuse pleure pleurer mort mourir danger dangereux interdit secret secrets verite mensonge honte fier fiere
reve cauchemar echec reussir reussite succes erreur erreurs piege arnaque scandale impossible jamais toujours pire
meilleur meilleure enorme gigantesque violent douleur souffrir bonheur rire drole absurde ridicule urgent
amazing crazy insane shocking fear terrible awful love hate angry sad happy cry dead death die danger dangerous forbidden
secret secrets truth lie shame proud dream nightmare fail failure success mistake mistakes trap scam scandal impossible
never always worst best huge pain suffer funny ridiculous urgent
""")

ADVICE = _set("""
conseil conseils astuce astuces methode technique strategie etape etapes regle regles raison raisons exemple comprendre
apprendre appris lecon solution resultat resultats probleme gagner economiser eviter arreter commencer changer ameliorer
savoir cle essentiel important preuve etude chiffre chiffres
tip tips trick method technique strategy step steps rule rules reason reasons example understand learn learned lesson
solution result results problem win save avoid stop start change improve key essential important proof study number
""")

TRENDS = _set("""
ia intelligence artificielle chatgpt claude algorithme tiktok youtube instagram reseaux argent business entreprise
entrepreneur investir investissement bourse crypto bitcoin immobilier salaire richesse riche millionnaire sante sport
musculation regime sommeil stress mental psychologie couple relation relations seduction productivite travail carriere
jeu gaming football foot politique climat voyage cuisine mode beaute education ecole parents enfants avenir technologie
artificial algorithm money startup invest investing stocks estate salary wealth rich millionaire health fitness diet
sleep mindset psychology dating relationship productivity career game politics climate travel cooking fashion beauty
school future technology
""")

ACTION = _set("""
dunk dunks dunke smash block blocks bloque contre contres clutch buzzer shot shots shoot shoots tir tirs panier paniers three threes
trois-points steal steals interception interceptions assist assists passe passes rebound rebond rebonds crossover layup slam
alley-oop poster score scores marque scored but buts goal goals winner wins gagne victoire overtime prolongation record finish comeback
""")

REACTION = _set("""
laugh laughing laughs react reacts reaction upset mad angry apologize apologizes apologized fan fans kid respect fight ejected talking trash prank
funny crying hug bench ref refs referee disrespect stare confused shocked celebrate
rire rit rigole reaction reagit enerve colere excuse excuses supporter supporters gamin respect bagarre expulse chambre chambrage blague drole
pleure banc arbitre regard celebre provoque provocation
""")

# emoji : débuts de mots (sans accents) qui le déclenchent
EMOJI_STEMS = {
    "💰": "argent money euro dollar salaire revenu income payer paye cash", "🤑": "riche rich million milliard billion",
    "📈": "croissance growth augment investi stock bourse", "📉": "baiss chut crash perte", "🔥": "feu fire chaud hot",
    "🚀": "lanc launch decoll startup rocket", "🧠": "cerveau brain intelligen pens mental psycho", "💡": "idee idea astuce solution",
    "❤️": "amour love aime coeur heart", "😂": "rire drole funny laugh rigol blague", "😱": "peur choc shock fear terrif",
    "🤯": "incroyable dingue insane crazy fou", "😡": "colere angry enerv rage", "😢": "triste sad pleur cry",
    "💀": "mort dead death mourir tue", "⚠️": "danger attention warning risque", "🚫": "interdi stop arret forbid jamais",
    "🤫": "secret", "🤥": "mensonge ment menteu liar lying", "🏆": "gagn win victoire champion succes reuss success", "❌": "erreur echec fail mistake faux",
    "⏰": "temps time heure minute retard", "📅": "jour semaine week mois annee year", "😴": "dormir sommeil sleep fatigue",
    "💪": "force fort strong muscl effort sport", "🏋️": "gym entrain workout", "🍔": "manger eat nourrit food repas",
    "☕": "cafe coffee", "💼": "travail boulot entreprise business job", "🤝": "client accord deal partenari",
    "📱": "telephone phone tiktok instagram appli", "💻": "ordinateur computer code logiciel internet", "🤖": "robot ia chatgpt algorithm",
    "🎮": "jeu game gaming joueur", "⚽": "foot football ballon", "🎵": "musique music chanson", "🎬": "film video cinema tourn",
    "📚": "livre book lire etude ecole school appren", "✍️": "ecri write", "🏠": "maison house immobilier appart", "🚗": "voiture car condui",
    "✈️": "avion voyage travel partir", "🌍": "monde world planete terre pays", "👶": "enfant bebe child baby", "👨‍👩‍👧": "famille family parents",
    "👑": "roi reine king queen", "🎯": "objectif but goal cible", "🔑": "cle key essentiel", "👀": "regard voir look watch",
    "🗣️": "parl speak dire talk", "🙏": "merci thank espoir", "🎉": "fete party celebr", "🎁": "cadeau gift gratuit free",
    "🧊": "froid cold glace", "🌙": "nuit night", "☀️": "soleil sun matin morning", "💊": "medicament medecin docteur sante health", "🔒": "securit prison bloqu",
    "🐶": "chien dog", "🐱": "chat cat", "🗳️": "politique vote election president", "⚖️": "loi justice law juge", "🕵️": "enquete cherch search",
}
# Mots exacts : trop courts pour être utilisés comme préfixes.
_EXACT = _set("accord ia but roi ment eat car cat dog law chat jour feu cle job win hot sun key vote loi fou tue film code cry week")

# Faux amis : « but » n'est pas un but en anglais, « car » n'est pas une voiture en français.
_FOREIGN = {"en": _set("but chat jour feu cle loi fou tue ment accord"), "fr": _set("car eat win hot sun key law cry week")}


def emoji_for(word: str, lang: str | None = None) -> str | None:
    n = norm(word)
    if n in _FOREIGN.get(lang or "", ()):
        return None
    if len(n) < 2 or n in STOP and n not in _EXACT:
        return None
    best = None
    for emo, stems in EMOJI_STEMS.items():
        for st in stems.split():
            if n == st:
                return emo
            if len(st) >= 4 and st not in _EXACT and n.startswith(st) and (best is None or len(st) > best[0]):
                best = (len(st), emo)
    return best[1] if best else None


def emoji_file(emo: str) -> str:
    return "-".join(f"{ord(c):x}" for c in emo if ord(c) != 0xFE0F) + ".png"
