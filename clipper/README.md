# Panther Clip

Outil personnel qui transforme une vidéo longue en clips courts prêts à publier, sur le principe d'Opus Clip :
choix des meilleurs passages, indice de viralité, recadrage vertical, sous-titres animés. Il tourne sur votre ordinateur,
sans abonnement, sans filigrane et sans limite de durée.

## Lancer

Il faut Python 3.11 ou plus récent ([python.org](https://www.python.org/downloads/)). ffmpeg est installé automatiquement s'il manque.

| Système | À faire |
|---|---|
| Windows | double-clic sur `lancer.bat` |
| macOS | double-clic sur `lancer.command` (la première fois : clic droit, Ouvrir) |
| Linux | `./lancer.sh` |

Le premier lancement installe les dépendances, puis ouvre <http://127.0.0.1:8765>. La première transcription télécharge aussi
le modèle vocal (environ 500 Mo).

## Ce que fait l'outil

1. **Import** : fichier, chemin local ou lien (YouTube, Twitch, Vimeo… via yt-dlp), avec une plage de temps facultative.
2. **Transcription** mot à mot, en local, avec Whisper.
3. **Choix des passages** selon la durée, le genre et les moments demandés.
4. **Indice de viralité** sur 99 : accroche (35 %), déroulé (25 %), valeur (25 %), tendance (15 %), chacun avec une note de A+ à F et une explication.
5. **Montage** : suivi du visage et de la personne qui parle, écran partagé à 2, 3 ou 4, écran + visage, jeu + visage, fond flou,
   zooms, silences et « euh » supprimés, sous-titres animés (8 styles), mots-clés en couleur, emojis, accroche, logo, son normalisé.
6. **Éditeur** : couper ou corriger un mot, changer le début et la fin, la mise en page, le style ou l'accroche, puis réexporter.

Formats : 9:16, 1:1, 4:5 et 16:9, en MP4 1080p.

## Analyse par Claude (conseillée)

Sans rien configurer, une analyse locale choisit et note les clips à partir d'indices de langage et de rythme (français et anglais).
Avec Claude, la transcription entière est comprise : meilleurs passages, titres et accroches rédigés, recherche de moments précis.

    ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart

Vous pouvez aussi coller une clé API dans **Réglages**. Seul le texte de la transcription est envoyé, jamais la vidéo.
L'usage est facturé par Anthropic, de l'ordre de quelques dizaines de centimes par heure de vidéo. Le modèle par défaut
(`claude-opus-5-6`) exige une conservation des données de 30 jours ; il se change avec la clé `model` de `data/settings.json`.

## Bon à savoir

- L'indice de viralité sert à trier les clips. Il ne prédit pas le nombre de vues ; la note « tendance » repère des thèmes
  porteurs, elle ne consulte pas les tendances du jour.
- Le choix des passages repose sur la parole : une vidéo sans voix ne donne pas de clips.
- Si YouTube exige une connexion, choisissez votre navigateur dans **Réglages > Cookies**. Si un site cesse de fonctionner,
  mettez yt-dlp à jour : `.venv/bin/python -m pip install -U "yt-dlp[default,deno]"` (`.venv\Scripts\python` sous Windows).
- Projets, clips et réglages sont dans `data/`. N'utilisez que des vidéos dont vous avez les droits.

## Développement

    .venv/bin/python -m pip install pytest httpx && .venv/bin/python -m pytest

| Fichier | Rôle |
|---|---|
| `store.py` | projets et file de travaux |
| `transcribe.py`, `analyze.py`, `lexicon.py` | transcription, choix et notation |
| `vision.py`, `reframe.py` | plans, visages, mise en page |
| `captions.py`, `render.py` | sous-titres et montage |
| `server.py`, `static/` | API locale et interface |

Ressources incluses : polices Anton, Bangers, Bebas Neue, Montserrat et Poppins (SIL OFL), emojis Noto (SIL OFL),
détecteur de visages YuNet d'OpenCV Zoo (MIT).
