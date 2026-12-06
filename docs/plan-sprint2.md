# Plan du Sprint 2 : ordre des tâches et dépendances

**16 tâches livrées, 12 à finir, 6 peuvent démarrer aujourd'hui.**
État de `develop` au 6 décembre 2026 (Team 03). Qui fait quoi, dans quel ordre, et ce qui attend quoi.

| Livrées | À démarrer maintenant | Attendent une autre tâche |
|:---:|:---:|:---:|
| **16 / 28** | **6** | **6** |

## 1. Tableau de l'équipe

Le chiffre devant chaque tâche donne l'ordre personnel de chacun.

| Membre | 1. Maintenant (aucun blocage) | 2. Ensuite (dès que la tâche indiquée est fusionnée) | 3. Enfin |
|---|---|---|---|
| **Mohamed TRIKI** · Agent IA · 6 livrées | ① Relectures de la vague 1, mesure des appels d'outils de qwen2.5:3b, `docs/sprint2-review.md` | ② Outil `search_documents` dans le registre de l'agent · *attend SA-53* | ③ Livraison : PR #83 develop → main, tag `v0.2.0-sprint2` · *attend toutes les tâches* |
| **Skandar Souissi** · RAG · 2 livrées, 6 restantes | ① **SA-53** Recherche dans la base vectorielle (livrer d'abord `embeddings.py`)<br>② **SA-57** Questions de test du RAG | ③ **SA-54** Passages retrouvés → LLM · *attend SA-53*<br>④ **SA-44** Extraction du texte · *se ferme avec SA-49* | ⑤ **SA-55** API de réponse avec sources · *attend SA-54*<br>⑥ **SA-58** Tester et améliorer le RAG · *attend SA-55, SA-57* |
| **Yassine Koubaa** · Documents et démarches · 2 livrées, 6 restantes | ① **SA-49** Indexation des PDF (PR #97 à refaire) · *fusion après `embeddings.py`*<br>② **SA-48** Compléter la détection des changements<br>③ **SA-74** Service de préinscription<br>④ **SA-75** Gestion des rendez-vous | ⑤ **SA-50** Modifications, suppressions, erreurs · *attend SA-49* | ⑥ **SA-76** L'agent accompagne les démarches · *attend SA-74, SA-75* |
| **Ibrahim Ben Abdallah** · Évaluation du candidat · 6 livrées | ① Suivi SA-79 : `start_interview` en outil « action » avec confirmation | Disponible : renfort à décider en équipe (par exemple SA-75) | — |

## 2. La fiche de chaque membre

Pour chacun : ce qui est livré, ce qu'il fait maintenant, et ce qu'il attend des autres (ou ce que les autres attendent de lui).

### Mohamed TRIKI · Agent IA
| | Tâche | Attend | Qui l'attend |
|---|---|---|---|
| ✅ Livré | SA-61, SA-62, SA-63, SA-65, SA-66, SA-67 (PR #84, #89) | — | — |
| ① Maintenant | Relire les PR : SA-53, SA-54, SA-55 (Skandar), suivi SA-79 (Ibrahim), SA-76 (Yassine) | les PR à relire | Skandar, Ibrahim, Yassine |
| ① Maintenant | Mesurer les appels d'outils de qwen2.5:3b sur le vrai modèle | Rien | — |
| ① Maintenant | Rédiger `docs/sprint2-review.md` | Rien | Livraison #83 |
| ② Ensuite | Outil `search_documents` dans le registre de l'agent (avec SA-54). Peut se coder dès maintenant avec une fausse recherche, PR en brouillon | **SA-53** (Skandar) pour être fusionné | — |
| ③ Enfin | Livraison : PR #83 develop → main, tag `v0.2.0-sprint2` | **toutes les tâches restantes** | Toute l'équipe |

### Skandar Souissi · RAG
| | Tâche | Attend | Qui l'attend |
|---|---|---|---|
| ✅ Livré | SA-45, SA-46 (PR #95) | — | — |
| ① Maintenant | **SA-53** Recherche vectorielle : livrer d'abord `app/services/embeddings.py` | Rien | **Yassine** (SA-49), **Mohamed** (outil de l'agent), lui-même (SA-54) |
| ② Maintenant | **SA-57** Questions de test du RAG | Rien | lui-même (SA-58) |
| ③ Ensuite | **SA-54** Passages retrouvés → LLM | SA-53 | lui-même (SA-55) |
| ④ Ensuite | **SA-44** Extraction du texte : se ferme avec `pdf_text.py` | **SA-49** (Yassine) | — |
| ⑤ Enfin | **SA-55** API de réponse avec sources | SA-54 | lui-même (SA-58) |
| ⑥ Enfin | **SA-58** Tester et améliorer le RAG | SA-55, SA-57 | Livraison #83 |

### Yassine Koubaa · Documents et démarches
| | Tâche | Attend | Qui l'attend |
|---|---|---|---|
| ✅ Livré | SA-41, SA-42 (PR #92) | — | — |
| ① Maintenant | **SA-49** Indexation des PDF, PR #97 à refaire sur `rag_chunks` (coder avec un faux embed) | `embeddings.py` (**Skandar**) pour être fusionné | **Skandar** (SA-44), lui-même (SA-50) |
| ② Maintenant | **SA-48** Compléter : tests, httpx, robots.txt | Rien | — |
| ③ Maintenant | **SA-74** Service de préinscription | Rien | lui-même (SA-76) |
| ④ Maintenant | **SA-75** Gestion des rendez-vous (renfort d'Ibrahim possible) | Rien | lui-même (SA-76) |
| ⑤ Ensuite | **SA-50** Modifications, suppressions, erreurs (PR #100 à adapter) | SA-49 | — |
| ⑥ Enfin | **SA-76** L'agent accompagne les démarches (outils « action » avec confirmation) | SA-74, SA-75 | Livraison #83 |

### Ibrahim Ben Abdallah · Évaluation du candidat
| | Tâche | Attend | Qui l'attend |
|---|---|---|---|
| ✅ Livré | SA-70, SA-71, SA-72, SA-78, SA-79, SA-80 (PR #6, #98, #99) | — | — |
| ① Maintenant | Suivi SA-79 : `start_interview` en outil « action » avec confirmation (règle SA-63), relu par Mohamed | Rien | Livraison #83 |
| ② Ensuite | Disponible en renfort : à décider en équipe (par exemple SA-75 de Yassine) | décision d'équipe | Yassine |
| — | Relire SA-57, SA-58 (Skandar) et SA-48, SA-74, SA-75 (Yassine) | les PR à relire | Skandar, Yassine |

## 3. Backlog complet du Sprint 2 (issues #42 à #82)

Toutes les issues du milestone Sprint 2, dans l'ordre du backlog : chaque story suivie de ses tâches.
**Attend** = ce qui doit être fusionné avant ; **Débloque** = ce qui attend cette issue.
États : ✅ Livré · 🟡 Maintenant (aucun blocage) · ⏳ Ensuite / Enfin (attend une autre issue).

| Issue | Type | Ticket | Intitulé | Assigné | État | Attend | Débloque |
|---|---|---|---|---|---|---|---|
| **#42** | Story | — | Gérer et publier les documents officiels | Yassine | ✅ Livré | — | — |
| #43 | Tâche | SA-41 | Développer les API de gestion des documents | Yassine | ✅ Livré (PR #92) | — | — |
| #44 | Tâche | SA-42 | Enregistrer les fichiers et leurs informations | Yassine | ✅ Livré (PR #92) | — | — |
| **#45** | Story | — | Préparer les documents pour la recherche intelligente (RAG) | Skandar | ⏳ Reste SA-44 | #46 SA-44 | — |
| #46 | Tâche | SA-44 | Extraire le texte des documents | Skandar | ⏳ Ensuite | #51 SA-49 (`pdf_text.py`) | — |
| #47 | Tâche | SA-45 | Découper les textes et générer les embeddings | Skandar | ✅ Livré (PR #95) | — | — |
| #48 | Tâche | SA-46 | Créer et alimenter la base de données vectorielle | Skandar | ✅ Livré (PR #95) | — | #51 SA-49, #54 SA-53 |
| **#49** | Story | — | Synchroniser automatiquement PostgreSQL et la base vectorielle | Yassine | ⏳ En cours | #50, #51, #52 | — |
| #50 | Tâche | SA-48 | Détecter les changements des documents | Yassine | 🟡 Maintenant (à compléter : tests, httpx) | — | — |
| #51 | Tâche | SA-49 | Automatiser le traitement et l'indexation | Yassine | 🟡 Maintenant (PR #97 à refaire) | `embeddings.py` de #54 SA-53 (pour fusionner) | #46 SA-44, #52 SA-50 |
| #52 | Tâche | SA-50 | Gérer les modifications, suppressions et erreurs | Yassine | ⏳ Ensuite (PR #100 à adapter) | #51 SA-49 | — |
| **#53** | Story | — | Répondre aux candidats à partir des documents officiels | Skandar | ⏳ À faire | #54, #55, #56 | — |
| #54 | Tâche | SA-53 | Développer la recherche dans la base vectorielle | Skandar | 🟡 Maintenant | — | #51 SA-49, #55 SA-54, outil agent (Mohamed) |
| #55 | Tâche | SA-54 | Transmettre les passages retrouvés au LLM | Skandar (+ Mohamed : outil de l'agent) | ⏳ Ensuite | #54 SA-53 | #56 SA-55 |
| #56 | Tâche | SA-55 | Créer une API de réponse avec sources | Skandar | ⏳ Enfin | #55 SA-54 | #59 SA-58 |
| **#57** | Story | — | Évaluer la qualité du système RAG | Skandar | ⏳ À faire | #58, #59 | — |
| #58 | Tâche | SA-57 | Préparer les questions de test du RAG | Skandar | 🟡 Maintenant | — | #59 SA-58 |
| #59 | Tâche | SA-58 | Tester et améliorer la recherche RAG | Skandar | ⏳ Enfin | #56 SA-55, #58 SA-57 | Livraison #83 |
| **#60** | Story | — | Concevoir et développer l'orchestration de l'agent IA | Mohamed | ✅ Livré | — | — |
| #61 | Tâche | SA-61 | Choisir l'architecture agentique | Mohamed | ✅ Livré (PR #84) | — | — |
| #62 | Tâche | SA-62 | Développer la sélection et l'appel des outils | Mohamed | ✅ Livré (PR #89) | — | — |
| #63 | Tâche | SA-63 | Sécuriser l'exécution des actions de l'agent | Mohamed | ✅ Livré (PR #89) | — | — |
| **#64** | Story | — | Proposer une orientation adaptée au profil du candidat | Mohamed | ✅ Livré | — | — |
| #65 | Tâche | SA-65 | Connecter les outils de consultation des formations | Mohamed | ✅ Livré (PR #89) | — | — |
| #66 | Tâche | SA-66 | Développer le parcours d'orientation personnalisée | Mohamed | ✅ Livré (PR #89) | — | — |
| #67 | Tâche | SA-67 | Préparer la configuration des outils disponibles | Mohamed | ✅ Livré (PR #89) | — | — |
| **#68** | Story | — | Obtenir une pré-analyse des équivalences académiques | Ibrahim | ✅ Livré | — | — |
| #69 | Tâche | SA-70 | Créer le dossier de demande d'équivalence | Ibrahim | ✅ Livré (PR #6) | — | — |
| #70 | Tâche | SA-71 | Comparer les matières et calculer les correspondances | Ibrahim | ✅ Livré (PR #98) | — | — |
| #71 | Tâche | SA-72 | Générer le rapport et préparer la décision humaine | Ibrahim | ✅ Livré (PR #98) | — | — |
| **#72** | Story | — | Effectuer une préinscription et réserver un rendez-vous | Yassine | ⏳ À faire | #73, #74, #75 | — |
| #73 | Tâche | SA-74 | Développer le service de préinscription | Yassine | 🟡 Maintenant | — | #75 SA-76 |
| #74 | Tâche | SA-75 | Développer la gestion des rendez-vous | Yassine (renfort Ibrahim possible) | 🟡 Maintenant | — | #75 SA-76 |
| #75 | Tâche | SA-76 | Permettre à l'agent d'accompagner ces démarches | Yassine | ⏳ Enfin | #73 SA-74, #74 SA-75 | Livraison #83 |
| **#76** | Story | — | Passer un entretien intelligent et recevoir un rapport de compétences | Ibrahim | ✅ Livré | — | — |
| #77 | Tâche | SA-78 | Créer la banque de questions et les critères d'évaluation | Ibrahim | ✅ Livré | — | — |
| #78 | Tâche | SA-79 | Développer l'entretien interactif | Ibrahim | ✅ Livré (PR #99), suivi `start_interview` 🟡 | — | — |
| #79 | Tâche | SA-80 | Évaluer les réponses et générer le rapport de compétences | Ibrahim | ✅ Livré (PR #99) | — | — |
| #80 | Tâche | SA-81 | Historique des discussions gardé dans le navigateur | Mohamed | ✅ Livré (PR #2) | — | — |
| #81 | Tâche | SA-82 | Connexion avec Google, Microsoft, Facebook et LinkedIn | Mohamed | ✅ Livré (PR #4) | — | — |
| #82 | Tâche | SA-83 | Règles métier définies par les responsables | Mohamed | ✅ Livré (PR #3) | — | #66 SA-66 (règles utilisées par l'agent) |

**Hors issue :** l'outil `search_documents` de l'agent (Mohamed, avec #55 SA-54, attend #54 SA-53) et la livraison PR #83 develop → main (Mohamed, attend #46, #50, #51, #52, #54, #55, #56, #58, #59, #73, #74, #75).

## 4. Les 12 tâches restantes, dans l'ordre

La colonne « Attend » dit ce qui doit être fusionné avant de pouvoir finir.

| Tâche | Issue | Intitulé | Assigné | Vague | Attend | Relecteur | À savoir |
|---|---|---|---|---|---|---|---|
| **SA-53** | #54 | Recherche dans la base vectorielle | Skandar | 1. Maintenant | Rien | Mohamed | Livrer d'abord `app/services/embeddings.py` (petite PR) : SA-49 et l'outil de l'agent en dépendent |
| **SA-57** | #58 | Questions de test du RAG | Skandar | 1. Maintenant | Rien | Ibrahim | Questions FR, tunisien, Arabizi, avec la source attendue |
| **SA-49** | #51 | Automatiser le traitement et l'indexation | Yassine | 1. Maintenant | `embeddings.py` (SA-53) | Skandar | PR #97 à refaire sur `rag_chunks`, sans migration. Coder dès maintenant avec un faux embed |
| **SA-48** | #50 | Détecter les changements des documents | Yassine | 1. Maintenant | Rien | Ibrahim | PR #93 fusionnée : ajouter les tests, httpx et robots.txt |
| **SA-74** | #73 | Service de préinscription | Yassine | 1. Maintenant | Rien | Ibrahim | Les tables existent déjà (migration 0002) |
| **SA-75** | #74 | Gestion des rendez-vous | Yassine | 1. Maintenant | Rien | Ibrahim | Tables déjà en base ; renfort d'Ibrahim possible |
| **SA-54** | #55 | Transmettre les passages retrouvés au LLM | Skandar | 2. Ensuite | SA-53 | Mohamed | Mohamed déclare l'outil `search_documents` dans le registre de l'agent |
| **SA-44** | #46 | Extraire le texte des documents | Skandar | 2. Ensuite | SA-49 | — | L'extraction des PDF arrive avec `pdf_text.py` (SA-49) : fermer l'issue à sa fusion |
| **SA-50** | #52 | Modifications, suppressions et erreurs | Yassine | 2. Ensuite | SA-49 | Skandar | PR #100 à adapter à `rag_chunks`, avec tests, vers `develop` |
| **SA-55** | #56 | API de réponse avec sources | Skandar | 3. Enfin | SA-54 | Mohamed | |
| **SA-76** | #75 | L'agent accompagne les démarches | Yassine | 3. Enfin | SA-74, SA-75 | Mohamed | Outils de l'agent en catégorie action, avec confirmation |
| **SA-58** | #59 | Tester et améliorer la recherche RAG | Skandar | 3. Enfin | SA-55, SA-57 | Ibrahim | |

> **Hors ticket, en parallèle :** Ibrahim passe `start_interview` en outil « action » avec confirmation (règle SA-63, suite de la PR #99), relu par Mohamed. Mohamed relit les PR de la vague 1, mesure les appels d'outils de qwen2.5:3b et rédige `docs/sprint2-review.md`. Ibrahim, ses tâches finies, est disponible en renfort : à décider en équipe (par exemple SA-75).

## 5. Déjà livré dans develop : 16 tâches

Fusionné et CI verte. SA-48 est fusionnée mais incomplète : elle figure dans les tâches restantes.

| Tâche | Issue | Intitulé | Assigné | Livré par |
|---|---|---|---|---|
| SA-41 | #43 | API de gestion des documents | Yassine | PR #92 |
| SA-42 | #44 | Enregistrer les fichiers et leurs informations | Yassine | PR #92 |
| SA-45 | #47 | Découper les textes et générer les embeddings | Skandar | PR #95 |
| SA-46 | #48 | Base de données vectorielle (`rag_chunks`) | Skandar | PR #95 |
| SA-61 | #61 | Architecture agentique (LangGraph) | Mohamed | PR #84 |
| SA-67 | #67 | Configuration des outils disponibles | Mohamed | PR #89 |
| SA-65 | #65 | Outils de consultation des formations | Mohamed | PR #89 |
| SA-66 | #66 | Parcours d'orientation personnalisée | Mohamed | PR #89 |
| SA-62 | #62 | Sélection et appel des outils | Mohamed | PR #89 |
| SA-63 | #63 | Sécuriser l'exécution des actions | Mohamed | PR #89 |
| SA-70 | #69 | Dossier de demande d'équivalence | Ibrahim | PR #6 |
| SA-71 | #70 | Comparer les matières | Ibrahim | PR #98 |
| SA-72 | #71 | Rapport et décision humaine | Ibrahim | PR #98 |
| SA-78 | #77 | Banque de questions et critères | Ibrahim | commit direct |
| SA-79 | #78 | Entretien interactif | Ibrahim | PR #99 |
| SA-80 | #79 | Évaluer les réponses, rapport de compétences | Ibrahim | PR #99 |

## 6. Sept règles pour ne plus se marcher dessus

1. **Une tâche, une issue, une branche.** Toujours partir de `develop` à jour : `git checkout develop && git pull`, puis `git checkout -b feature/SA-xx-nom`. Ne jamais copier un ancien dossier par-dessus le dépôt.
2. **Une PR par tâche, vers develop.** Titre `SA-xx: …`, description remplie, `Closes #issue`, CI verte, une approbation du relecteur indiqué. On ne fusionne pas une PR marquée « changes requested ».
3. **Migrations : un numéro à la fois.** Prochaine libre : `0012`. L'annoncer à l'équipe avant de la créer ; `down_revision` = la dernière de develop. Jamais de révision de fusion.
4. **Une seule base vectorielle.** Tous les passages vont dans `rag_chunks`, avec le modèle e5 et `app/services/embeddings.py` (préfixes `passage:` et `query:`). Changer de modèle = décision d'équipe et réindexation complète.
5. **Des tests pour chaque fonctionnalité.** `cd backend && pytest` avant la PR. Réseau, LLM et embeddings simulés dans les tests.
6. **L'agent n'écrit jamais sans confirmation.** Un outil qui crée ou modifie des données est déclaré `kind=action` avec sa question de confirmation. Aucune décision officielle par l'IA : statuts via `change_status()` par un humain.
7. **Dépendance = le dire dans la PR.** Si une PR attend une autre, l'écrire en tête de description (« Dépend de #… ») et la passer en brouillon jusqu'à la fusion de l'autre.

## 7. Issues à fermer : le travail est fait

Ces issues sont encore ouvertes alors que le code est dans `develop`. « Closes #… » ne ferme une issue qu'à la fusion dans la branche par défaut (`main`) : il faut les fermer à la main, ou elles se fermeront avec la PR de livraison #83.

#43 SA-41 · #44 SA-42 · #47 SA-45 · #48 SA-46 · #61 SA-61 · #67 SA-67 · #65 SA-65 · #66 SA-66 · #62 SA-62 · #63 SA-63 · #69 SA-70 · #70 SA-71 · #71 SA-72 · #77 SA-78 · #78 SA-79 · #79 SA-80 · et les stories terminées #42, #60, #64, #68, #76.

---
Sources : issues et PR GitHub du dépôt, milestone Sprint 2, et relecture du code de `develop` (commit 8a98fa3 et suivants).
