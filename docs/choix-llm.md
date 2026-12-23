# Évaluation et choix du modèle de langage (SA-31)

> Résultats du banc automatique communiqués par l'équipe. Les résultats d'évaluation humaine
> (`*_notation_humaine.csv`) restent à ajouter lorsqu'ils seront disponibles.
> Ce document sert directement pour la partie « Résultats & validation » de la présentation.

## 1. Besoin

SmartCampus AI doit comprendre et répondre à des futurs étudiants tunisiens :
- en **français**, en **dialecte tunisien** (lettres arabes) et en **Arabizi** (lettres latines + chiffres 3, 7, 9, 5), souvent mélangés (code-switching) ;
- sans **inventer** d'informations officielles (frais, conditions, dates) ;
- avec une latence acceptable pour un chat (objectif provisoire : moins de 10 secondes en moyenne) ;
- avec un modèle **open-source** adaptable par LoRA/QLoRA (exigence du sujet).

Contraintes matérielles de l'équipe : PC portable i7, 16 Go RAM, RTX 3050 4 Go ; dans Docker, Ollama tourne
sur le CPU seul (GPU non utilisé). Kaggle / Colab (GPU T4 16 Go) pour les modèles 7–12B.

## 2. Modèles évalués

| Modèle | Taille | Licence | Accès (Ollama / API) | Pourquoi | État |
|---|---|---|---|---|---|
| `qwen2.5:3b` | 3,1 B (Q4_K_M) | Qwen Research License | Ollama | modèle par défaut existant, multilingue dont l'arabe | ✅ évalué (poste local et T4) |
| `llama3.2:3b` | 3,2 B | Llama 3.2 Community License | Ollama | référence Meta de taille comparable | ✅ évalué (T4) |
| `gemma2:2b` | 2,6 B (Q4_0) | Gemma Terms of Use | Ollama | petit candidat, faible latence | ✅ évalué (T4) |
| `phi3.5:3.8b` | 3,8 B | Microsoft | Ollama | candidat compact supplémentaire | ✅ évalué (T4) |
| `qwen3:4b` | 4 B | Qwen License | Ollama | candidat multilingue plus récent | ✅ évalué (T4) |
| `gemma3:4b` | 4 B | Gemma Terms of Use | Ollama | candidat compact supplémentaire | ⚠️ résultats non fournis (extrait incomplet) |

## 3. Protocole

- **Jeu de test** : 66 questions (`llm-eval/dataset.jsonl`), réparties à parts égales entre FR, tunisien et Arabizi,
  couvrant 9 intentions (infos formation, conditions, frais, comparaison, orientation, préinscription, rendez-vous,
  salutation, hors-sujet). La provenance des questions (équipe / lycéens) n'est pas détaillée dans les résultats
  transmis.
- **Mêmes conditions pour tous les modèles** : même prompt système, même contexte, température 0 pour la
  classification et 0,3 pour la génération, même machine.
- **Métriques automatiques** : `intent_acc` (compréhension), `langid_acc` (identification de la langue),
  `lang_consistency` (répond dans la langue du candidat), `fee_hallucination` (invente un montant),
  latence moyenne et p95.
- **Évaluation humaine** : [N] évaluateurs notent de 1 à 5 la pertinence et le naturel de la langue
  (fichiers `results/*_notation_humaine.csv`), moyenne des notes.
- **Score global** (`score()` de `llm-eval/evaluate.py`) : 35 % `intent_acc`, 15 % `langid_acc`, 25 %
  `lang_consistency`, 15 % absence d'hallucination de frais (100 − `fee_hallucination`), 10 % rapidité
  (100 − 10 × latence moyenne en s, plancher 0 : nulle au-delà de 10 s). Ce n'est pas un score humain.

## 4. Résultats

### 4.0 Mesure préliminaire sur poste local

Premiers essais à la main, avant le banc complet : ils servent à choisir la machine d'évaluation.

| Machine | Modèle | Exécution | Question | Latence | Langue de la réponse |
|---|---|---|---|---|---|
| PC portable, RTX 3050 4 Go, 16 Go RAM (7,6 Go alloués à Docker) | `gemma2:2b` (Ollama 0.40, Docker) | CPU (GPU non initialisé dans le conteneur) | « chnowa el far9 bin prepa w licence ? » + contexte officiel (24 formations) | 264 s (1er chargement du modèle compris) | français (question en Arabizi) |
| même poste, CPU (`ollama ps` : 100 % CPU) | `qwen2.5:3b` | backend complet (prompt système + contexte officiel) | « Quelle est la différence entre la Prépa et la Licence ? » | 7 s | français ✓ — contenu imprécis : présente la Prépa comme une préparation à la Licence |
| même poste, CPU | `qwen2.5:3b` | idem, 2ᵉ tour | « chnowa el far9 bin prepa w licence ? » | 8 s | mélange Arabizi / français (« El far9 bin prépa est un cycle… ») |

Conclusion : un modèle 3B répond en quelques secondes sur ce poste (utilisable pour le développement et la démo),
mais la qualité en Arabizi et l'exactitude sont insuffisantes sur ces deux exemples. Les modèles 7–9B sont évalués
sur un GPU T4 Kaggle avec `llm-eval/kaggle_colab_eval.ipynb`.

### 4.1 Banc complet sur poste local (référence antérieure)

Machine : PC portable i7, 16 Go RAM, CPU seul (Ollama dans Docker, 7,6 Go alloués, d'autres conteneurs actifs).
Une mesure antérieure sur 66 questions est consignée ci-dessous. Elle n'est pas directement comparable au
nouveau banc T4 (machine et exécution différentes). Résultats bruts : `llm-eval/results/summary.md` et `*.jsonl`.

| model | score | intent_acc | intent_fr | intent_tn | intent_arabizi | langid_acc | lang_consistency | lang_exact | fee_hallucination | latency_mean_s | latency_p95_s | errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `qwen2.5:3b` | 59.3 | 66.7 | 81.8 | 68.2 | 50.0 | 21.2 | 71.2 | 42.4 | 0.0 | 20.56 | 180.0 | 5 |

Métriques en %, latences en secondes. Lecture pour `qwen2.5:3b` :
- **5 appels échoués sur 66** (4 dépassements du délai de 180 s, 1 erreur 500 d'Ollama), comptés comme faux et à
  180 s : ils tirent la latence moyenne et le p95 vers le haut. Sur les 61 réponses obtenues : latence moyenne
  **7,5 s**, médiane **4,5 s**. Cause probable : machine chargée (CPU seul, autres conteneurs actifs).
- **Arabizi à 50 %** de compréhension : sous le seuil de 60 % fixé au §3 ; le modèle ne peut pas être retenu tel quel.
- **Identification de la langue faible (21,2 %)** : le modèle confond souvent tunisien, Arabizi et français.
- **Aucun montant de frais inventé** (0 %) avec le contexte fourni.

Les latences de ce tableau ne se comparent pas à celles du banc T4 (machine différente).

### 4.2 Banc GPU T4 (résultats communiqués)

Machine indiquée dans les rapports : deux Tesla T4 de 15 360 MiB chacune. Les durées d'évaluation rapportées
varient selon le modèle ; les latences ci-dessous sont celles mesurées par le banc, et non la durée totale
d'évaluation.

| model | score | intent_acc | intent_fr | intent_tn | intent_arabizi | langid_acc | lang_consistency | lang_exact | fee_hallucination | latency_mean_s | latency_p95_s | errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `qwen3:4b` | 72.3 | 69.7 | 100.0 | 59.1 | 50.0 | 87.9 | 78.8 | 53.0 | 0.0 | 53.79 | 106.87 | 0 |
| `llama3.2:3b` | 55.9 | 60.6 | 81.8 | 45.5 | 54.5 | 56.1 | 65.2 | 42.4 | 66.7 | 5.02 | 5.81 | 1 |
| `gemma2:2b` | 54.9 | 63.6 | 81.8 | 59.1 | 50.0 | 47.0 | 37.9 | 31.8 | 33.3 | 3.86 | 1.88 | 1 |
| `qwen2.5:3b` | 53.7 | 56.1 | 68.2 | 59.1 | 40.9 | 13.6 | 68.2 | 42.4 | 0.0 | 22.65 | 180.0 | 8 |
| `phi3.5:3.8b` | 43.5 | 36.4 | 50.0 | 31.8 | 27.3 | 39.4 | 39.4 | 28.8 | 0.0 | 10.65 | 14.48 | 1 |
| `gemma3:4b` | ⏳ | | | | | | | | | | | |

Métriques en %, latences en secondes. Les valeurs du tableau sont reprises telles que communiquées par le banc.
Pour `gemma2:2b`, le p95 (1,88 s) est inférieur à la moyenne (3,86 s) ; vérifier la méthode de calcul et le
traitement de l'appel échoué avant de comparer ce percentile aux autres modèles.

Observations ponctuelles visibles dans l'extrait des sorties (Q49–Q66) :

- `qwen2.5:3b` a notamment une erreur Q57 à 180 s ; le bilan global compte 8 erreurs.
- `llama3.2:3b` réussit plusieurs questions tunisiennes Q53–Q56, mais les questions Arabizi Q57–Q60 affichées
  ont une langue incorrecte.
- `gemma2:2b` répond rapidement dans les lignes affichées, mais y échoue souvent à conserver la langue Arabizi.
- `qwen3:4b` réussit les trois dernières questions affichées (Q64–Q66) pour l'intention, avec une durée élevée
  (47,0 à 72,6 s) ; Q65 ne respecte pas la langue attendue.

Ces exemples sont illustratifs uniquement ; les pourcentages agrégés du tableau portent sur le jeu complet.

Évaluation humaine (moyenne /5) :

| Modèle | Pertinence FR | Pertinence TN | Pertinence Arabizi | Naturel de la langue |
|---|---|---|---|---|
| En attente des fichiers `*_notation_humaine.csv` | | | | |

## 5. Analyse

- **Écart entre langues** : le français est le meilleur domaine pour tous les modèles du tableau T4. `qwen3:4b`
  atteint 100 % d'intentions en français mais 50 % en Arabizi ; `phi3.5:3.8b` obtient respectivement 50 % et
  27,3 %. Les métriques de langue montrent aussi une difficulté de variété exacte, particulièrement pour
  `gemma2:2b` (31,8 %) et `phi3.5:3.8b` (28,8 %).
- **Compréhension des intentions** : `qwen3:4b` a le meilleur score global (72,3) et `intent_acc` (69,7 %).
  `gemma2:2b` est le plus rapide en moyenne (3,86 s) parmi les modèles affichés dont le p95 est sous 15 s,
  mais sa cohérence de langue est faible (37,9 %).
- **Hallucinations de frais** : `qwen3:4b`, `qwen2.5:3b` et `phi3.5:3.8b` affichent 0,0 % ; `gemma2:2b`
  affiche 33,3 % et `llama3.2:3b` 66,7 %. Ces scores ne sont pas remplacés par des comptes de cas, car le
  dénominateur des questions sur les frais n'est pas fourni.
- **Latence et erreurs** : `qwen3:4b` est le plus performant globalement mais a une moyenne de 53,79 s et un
  p95 de 106,87 s, incompatibles avec une expérience chat interactive sans optimisation. `qwen2.5:3b` a 8
  erreurs et un p95 de 180 s. `llama3.2:3b` est plus stable en latence (5,02 s moyenne) mais son taux
  d'hallucination sur les frais le rend risqué sans garde-fous applicatifs.

## 6. Décision

**Meilleur résultat hors latence : `qwen3:4b`**, avec le score global le plus élevé (72,3), la meilleure
identification de langue (87,9 %) et 0,0 % d'hallucination de frais. Toutefois, sa latence (53,79 s en moyenne,
106,87 s au p95) ne permet pas de le recommander tel quel comme modèle synchrone de production.

**Décision de mise en production : aucun vainqueur n'est validé en l'état.** `gemma2:2b` est le candidat
latence (3,86 s moyenne) mais ses métriques de langue (37,9 % de cohérence, 31,8 % exacte) et ses
hallucinations de frais (33,3 %) sont insuffisantes. `llama3.2:3b` est plus cohérent en langue (65,2 %) et
rapide (5,02 s), mais ses hallucinations de frais (66,7 %) sont bloquantes pour les réponses financières.
Conserver le modèle configuré actuel tant qu'un RAG/contrôle déterministe des frais et une validation humaine
complémentaire n'ont pas été évalués.

Configuration actuelle du dépôt : `LLM_MODEL=qwen2.5:3b` dans `.env.example`. Ce choix reste celui de
l'application, pas le gagnant de ce nouveau banc ; les résultats montrent 8 erreurs et 22,65 s de latence
moyenne dans l'évaluation T4. Une décision de remplacement nécessite d'abord une nouvelle mesure de bout en
bout avec le RAG et le matériel cible.

## 7. Limites et suite

- Limites du protocole : jeu de test limité à 66 questions ; le résultat `gemma3:4b` n'est pas disponible dans
  l'extrait ; les temps sont très variables et les erreurs influencent les latences ; aucun résultat de
  notation humaine n'a été transmis ; la métrique `fee_hallucination` doit être accompagnée de son dénominateur.
- **Adaptation prévue (Sprint 5)** : fine-tuning LoRA/QLoRA de `qwen3:4b` (candidat qualité, sous réserve de
  réduire sa latence) sur un corpus de questions-réponses
  tunisien/Arabizi sur les formations, puis **même banc de test** pour mesurer le gain (avant/après).
- Le RAG (Sprint 2) réduira les hallucinations sur les informations officielles : on mesurera à nouveau
  `fee_hallucination` avec le contexte RAG.

## 8. Plan d'adaptation LoRA (à détailler au Sprint 5)

| Étape | Contenu | Chiffres à renseigner |
|---|---|---|
| Données | questions-réponses FR / tunisien / Arabizi sur les formations, validées par l'équipe | [ ] paires, dont [ ] en Arabizi |
| Méthode | QLoRA 4 bits sur [modèle de base], rang [ ], [ ] époques | GPU utilisé : [ ] |
| Évaluation | **même** `evaluate.py` et même `dataset.jsonl`, avant / après | gain `intent_arabizi` : [ ] points |
| Critère | adopter le modèle adapté seulement s'il améliore le score sans augmenter `fee_hallucination` | à valider sur le banc avant/après |
