# Comprendre le tunisien et l'Arabizi

Le modèle actuel (`qwen2.5:3b`) ne reconnaît que 41 à 50 % des intentions en Arabizi ([choix-llm.md](choix-llm.md)).
Deux leviers : un meilleur modèle, et un **lexique** qui traduit les mots courants avant le modèle.

## Le lexique

[`backend/app/llm/derja.py`](../backend/app/llm/derja.py) : mots tunisiens en Arabizi et en lettres arabes, avec leur sens
en français. Il réunit les variantes d'écriture (`kifech` = `kifach`, `7` = `h`, `9` = `q`) et les terminaisons.

> « 9adech ta5ou el iit fel 3am lel licence ? » → « combien prendre iit année licence ? »

Réglage `DIALECT_MODE` dans `.env` :

| Valeur | Recherche dans les documents | Chat |
|---|---|---|
| `llm` | question reformulée par le modèle (un appel de plus) ; lexique si le modèle ne répond pas | inchangé |
| `lexique` (défaut) | question traduite mot à mot, sans appel au modèle | le sens des mots reconnus est donné au modèle |

## Ce qui est mesuré

Bon passage officiel trouvé dans les 5 premiers (`hit@5`), vrai encodeur E5, tunisien et Arabizi ensemble :

| Questions | Telles quelles | Lexique | Reformulation par `qwen2.5:3b` |
|---|---|---|---|
| Banc SA-57 (24), **vues** en écrivant le lexique | 25 % | 83 % | 62 % |
| Série N (24), jamais vues | 33 % | 50 % | à mesurer |
| Série P (24), jamais vues, après ajout des terminaisons | 29 % | 62 % | à mesurer |

Mesure du 02/01/2027, avec les extraits élargis (`docs/rag-recherche-reponse.md` § 11) : la réponse est dans le texte donné au
modèle pour 19 questions sur 24 de la **série S**, écrite avant d'enrichir le lexique. Une quarantaine d'entrées ajoutées
ensuite n'ont rien changé sur cette série (19 / 24) : elles n'aident que les questions dont elles viennent (série N : 20 → 24).

Le 83 % est donc flatteur : **sur des questions nouvelles, compter 50 à 62 %**. Les séries N et P
(`llm-eval/rag/questions_dialecte.jsonl`) ont été écrites par l'auteur du lexique, pas par des lycéens.

## Pourquoi le lexique par défaut

Vraies réponses du chat sur Kaggle (02/01/2027, tunisien et Arabizi, réponses contenant les faits attendus) :

| Modèle | Réglage | Banc SA-57 (32) | Série N (24) | Série P (24) |
|---|---|---:|---:|---:|
| `qwen2.5:3b` | `llm` | 21 | 5 | 8 |
| `qwen2.5:3b` | `lexique` | 22 | 7 | 14 |
| `qwen2.5:7b-instruct` | `llm` | 22 | 9 | 10 |
| `qwen2.5:7b-instruct` | `lexique` | **30** | **14** | **16** |

Le lexique gagne dans chaque cas et évite un appel au modèle. Mesuré avant les derniers mots ajoutés au lexique.

## Réponse en français

Mesuré avec le vrai `qwen2.5:3b` (01/01/2027) : il comprend une partie du tunisien mais ne sait pas l'écrire (mots sans
sens, phrases en boucle). Par défaut (`CHAT_DIALECT_REPLY=fr`), le candidat écrit comme il veut et le chat répond **en
français** ; une phrase fixe dans sa langue le lui explique au début de la conversation. `CHAT_DIALECT_REPLY=same` rétablit
la réponse dans la langue du candidat, pour un modèle qui la maîtrise. Les trois phrases fixes (`FRENCH_REPLY_NOTE`,
`backend/app/api/routes_chat.py`) sont **à relire par l'équipe**.

## Ce qui reste à faire

1. Faire relire le lexique par l'équipe, et ajouter les mots que les candidats emploient vraiment.
2. Écrire de nouvelles questions avec des personnes extérieures, sans regarder le lexique.

Pour ajouter un mot : une ligne « sens français : variantes » dans `derja.py`. Ne pas ajouter un mot à plusieurs sens
(`jem3a` : semaine ou université).
