# Ce qui sépare un clip qui marche d'un clip qui échoue

Étude faite en décembre 2026 pour régler Panther Clip. Elle porte sur des jeux de données publics de vraies vidéos, pas sur une
navigation dans l'application TikTok.

## Données

| Source | Ce qu'on y a comparé |
|---|---|
| [200 000 TikTok, toutes les vidéos de 1 800 créateurs](https://huggingface.co/datasets/lingbow/tiktok-video-engagement-200k) | vues, textes à l'écran, paroles (28 000 vidéos parlées) |
| [58 000 TikTok très vus](https://huggingface.co/datasets/Shofo/shofo-tiktok-general-small) | 185 paires succès/échec du même créateur analysées image par image, plus 132 gros succès parlés ; 2,7 millions de commentaires |
| [Snapchat Spotlight, rétention mesurée](https://huggingface.co/datasets/tcm03/SnapUGC_0) | 852 vidéos analysées image par image : la moitié retient, l'autre fait fuir |
| [TikTok de mai 2026](https://huggingface.co/datasets/datasocial/tiktok-5.6B-videos) | 3 500 vidéos françaises |

« ×1,10 » signifie 10 % de vues en plus **pour un même créateur** : on élimine ainsi l'effet du nombre d'abonnés.
Un « succès » fait au moins cinq fois la médiane de son créateur.

## Accroche

| Les premiers mots… | Vues | | Les premiers mots… | Vues |
|---|---|---|---|---|
| rapportent une parole, parlent de quelqu'un d'autre | ×1,07 | | racontent sa journée, « just », « today » | ×0,93 |
| posent une question | ×1,06 | | « aujourd'hui on va… » | ×0,94 |
| contiennent un chiffre | ×1,05 | | « so, um, okay… » | ×0,96 |
| annoncent un problème | ×1,05 | | saluent : 8,1 % de succès contre 11,1 % | ×0,97 |

Pris ensemble, les signaux les plus nets sont le dialogue (+12 %), l'histoire centrée sur d'autres personnes (+14 %) et la révélation
(+8 %) ; à l'inverse, le ressenti personnel et la routine (−7 % chacun).

## Texte à l'écran

| Longueur | Vues | Succès |
|---|---|---|
| aucun | ×0,96 | 5,5 % |
| 2 à 5 mots | ×0,93 à 0,95 | 5 à 7 % |
| 10 à 16 mots | ×1,01 à 1,02 | 9 % |
| 17 à 30 mots | ×1,09 à 1,12 | 10 à 11 % |

(Les lignes « 2 mots et plus » se comparent entre vidéos avec texte.) Les titres qui racontent un fait (« il a dit », « elle a trouvé »)
font ×1,13, ceux sur un proche ×1,13 ; « routine » et « vlog » ×0,92. En français : 3,2 % de vidéos à plus de 100 000 vues avec un titre
de 9 à 20 mots, 1,1 % sans texte. Sur Snapchat, 60 % des vidéos avec un texte dès la première image retiennent, 34 % sans.

## Emojis

Aucun effet mesurable : de 0 à plus de 5 emojis dans le texte, les vues restent entre ×1,02 et ×1,06. Dans 2,7 millions de commentaires,
aucune plainte repérée sur leur excès. Ils ne font ni gagner ni perdre : autant en mettre peu.

## Coupes et rythme

Part des vidéos parlées qui retiennent (moyenne : 56 %, Snapchat) :

| | Oui | Non |
|---|---|---|
| Voix dans les 0,3 première seconde | 67 % | 38 % si elle arrive après 1 s |
| Premier changement de plan avant 5 s | 69 % | 43 % après 10 s |
| Plan le plus long de 5 s au plus | 65 % | 47 % au-delà de 12 s |
| Fin 0,3 s au plus après le dernier mot | 61 % | 46 % après 1 s |

**Ne pas surcouper pour autant.** Dans les 185 paires TikTok du même créateur, le succès n'est pas plus coupé que l'échec ; il l'est même
un peu moins (12 contre 13 coupes par minute). Et les écarts du tableau ci-dessus n'y apparaissent pas sur les vues : ils jouent sur
l'attention, ils ne suffisent pas à faire un succès. Le sujet compte plus que le montage.

## Fin

Question finale ×1,13 ; au revoir ou merci ×0,91 (7,7 % de succès contre 11,2 %). Les plaintes lues en commentaires : intro trop longue,
« viens-en au fait », et surtout une vidéo coupée juste avant le moment attendu.

## Durée

Peu d'effet : ×0,98 à ×1,02 entre 10 et 120 secondes, avec un peu plus de succès entre 60 et 120 s. L'histoire décide de la durée.

## Choix du passage

Dans les paires lues une à une, les succès montrent une situation précise entre des personnes ; les échecs parlent d'un sujet général,
remercient ou vendent. En sport, 12,4 % de succès quand le texte évoque une réaction, une dispute ou un échange, 7,7 % sinon.
Exemple chez ESPN : Embiid qui s'excuse d'avoir marché sur la tête de Grant Williams (33,7 M de vues) contre « Jordan Miller bag work »
(moins de 50 000 au moment du relevé, vidéo récente).

## Ce que l'outil en fait

| Constat | Dans Panther Clip |
|---|---|
| Ouverture | notes refaites ; salutations, annonces et mots d'élan retirés ; voix à 0,12 s |
| Titre | situation en 9 à 18 mots, visible dès la première image, jamais la dernière phrase |
| Emojis | un toutes les 8 secondes au plus (4 auparavant) |
| Plans | un changement de cadrage au moins toutes les 5,5 s, sans morceau de moins de 0,45 s entre deux silences coupés |
| Coupes | jamais sur le mot voisin ; fin 0,2 s après le dernier mot |
| Extrait | une histoire est prise depuis son début, et le clip s'arrête avant de changer de sujet |
| Fin | « merci », « abonnez-vous » et moments annoncés mais absents pénalisés ou retirés |
| Valeur | paroles rapportées, personnes et enjeu avant les mots « forts » ou « utiles », qui ne distinguaient rien |

Sur 11 439 vidéos parlées, les 20 % les mieux notées par l'analyse locale comptent 12,7 % de succès, les 20 % les moins bien notées 9,8 %.
Avec l'ancienne notation : 10,9 % et 12,0 %, soit aucun tri utile. Ce sont les vidéos qui ont servi à fixer les règles ; en validation
croisée sur des créateurs mis de côté, un modèle fondé sur les mêmes signaux donne un écart du même ordre (13,2 % contre 8,2 %).

## Limites

- Ce sont des corrélations, modestes : le créateur, le sujet et le hasard pèsent bien plus que chaque détail.
- Les mesures sur la parole viennent de vidéos en anglais ; les règles françaises en sont la transposition.
- La rétention vient de Snapchat : TikTok ne publie pas la sienne.
- La notation par Claude suit ces critères, mais elle n'a pas été mesurée sur ces vidéos.
