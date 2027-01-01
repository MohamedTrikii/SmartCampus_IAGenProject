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
| `llm` (défaut) | question reformulée par le modèle (un appel de plus) ; lexique si le modèle ne répond pas | inchangé |
| `lexique` | question traduite mot à mot, sans appel au modèle | le sens des mots reconnus est donné au modèle |

## Ce qui est mesuré

Bon passage officiel trouvé dans les 5 premiers (`hit@5`), vrai encodeur E5, tunisien et Arabizi ensemble :

| Questions | Telles quelles | Lexique | Reformulation par `qwen2.5:3b` |
|---|---|---|---|
| Banc SA-57 (24), **vues** en écrivant le lexique | 25 % | 83 % | 62 % |
| Série N (24), jamais vues | 33 % | 50 % | à mesurer |
| Série P (24), jamais vues, après ajout des terminaisons | 29 % | 62 % | à mesurer |

Le 83 % est donc flatteur : **sur des questions nouvelles, compter 50 à 62 %**. Les séries N et P
(`llm-eval/rag/questions_dialecte.jsonl`) ont été écrites par l'auteur du lexique, pas par des lycéens.

## Ce qui reste à faire

1. Lancer `llm-eval/kaggle_essai_chat.ipynb` : il compare les deux réglages avec deux modèles, sur les vraies réponses.
   **Le réglage par défaut ne change qu'après ce résultat.**
2. Faire relire le lexique par l'équipe, et ajouter les mots que les candidats emploient vraiment.
3. Écrire de nouvelles questions avec des personnes extérieures, sans regarder le lexique.

Pour ajouter un mot : une ligne « sens français : variantes » dans `derja.py`. Ne pas ajouter un mot à plusieurs sens
(`jem3a` : semaine ou université).
