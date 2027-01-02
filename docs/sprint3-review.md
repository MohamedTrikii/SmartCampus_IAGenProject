# Sprint 3 « Intégration pilote » — revue de sprint

**Période** : 14 → 27 décembre 2026 (dates de `repartition-sprint3.md`), prolongée jusqu'au 1er janvier 2027 ·
**Équipe** : Team 03 · **Dépôt** : https://github.com/MohamedTrikii/SmartCampus_IAGenProject

**Objectif du sprint** : livrer une version pilote utilisable de bout en bout. Le candidat discute avec l'agent
sans compte, s'identifie si besoin, consulte les formations, se préinscrit et réserve un rendez-vous ; le
responsable gère les documents, le catalogue et les dossiers.

**Verdict** : objectif **atteint dans le code, pas encore démontré en conditions réelles**. Tous les écrans prévus sont
dans `develop`, et le parcours complet (chat → compte → préinscription → QCM → rendez-vous → décision humaine) est joué
dans un navigateur à chaque PR. Il reste à suivre le guide pilote (SA-102) sur un autre poste et à jouer la démo une fois
avec le vrai modèle de langage, E5 et PostgreSQL ensemble.

**Qualité mesurée sur `develop` (01/01/2027)** : 597 tests `pytest`, 105 tests `vitest` et 19 parcours Playwright verts.
La CI vérifie aussi les migrations (PostgreSQL 16 + pgvector) et la construction des images Docker. Dans les parcours, le
modèle de langage et les embeddings sont simulés : ils vérifient l'application, pas la qualité des réponses.

## 1. État des 13 tâches et preuves

Règle appliquée (Definition of Done) : une tâche est **faite** quand sa PR est fusionnée dans `develop`, CI verte et
relue. « Responsable » = membre à qui la tâche est attribuée ; l'auteur de chaque PR est visible sur GitHub.

État au 01/01/2027 : **12 faites sur 13**, 1 à terminer.

| Story | Tâche | Responsable | État | Preuve ou reste à faire |
|---|---|---|---|---|
| SA-82 Discuter sans compte | SA-83 Interface de conversation | Mohamed | ✅ | #146 (réponses avec sources), #155 (Réessayer, mobile), #156 (Confirmer / Annuler) |
| | SA-84 Connexion progressive et reprise | Mohamed | ✅ | #153 |
| SA-85 Formations et recommandations | SA-86 Pages catalogue et tarifs | Yassine | ✅ | #164, #170 (version de Yassine), #172 (les deux versions réunies) |
| | SA-87 Orientation personnalisée | Mohamed | ✅ | #150, #174 (conditions non renseignées signalées) |
| SA-88 Préinscription et rendez-vous | SA-89 Formulaire de préinscription | Yassine | ✅ | #165 |
| | SA-90 Réservation des rendez-vous | Yassine | ✅ | #159 (API), #166 (écran) |
| SA-92 Documents officiels | SA-93 Interface de gestion documentaire | Skandar | ✅ | #149 (publication), #168 (écran) |
| | SA-94 Suivi de la base vectorielle | Skandar | ✅ | #160 (état de l'index), #169 (indexation en arrière-plan) |
| SA-95 Catalogue et dossiers | SA-96 Gestion formations et tarifs | Ibrahim | ✅ | #151 |
| | SA-97 Suivi des candidats | Ibrahim | ✅ | #152 |
| SA-99 Intégration et validation | SA-100 Connecter interfaces, backend et IA | Mohamed | ✅ | #148, #154, #161, #162, #173 (écrans vérifiés par rôle, Docker), #174 (ergonomie et sécurité) |
| | SA-101 Tester les parcours complets | Skandar | ✅ | #171, [rapport avec captures](tests-parcours.md) |
| | SA-102 Version pilote et guide | Ibrahim | 🟡 | #175 : [guide-pilote.md](guide-pilote.md) relu et fusionné ; reste à le suivre sur un autre poste |

Travail hors tâches du sprint, fusionné pendant la période : #145 (SA-57, SA-58 : jeu de test et réglages de la
recherche RAG, reliquat du Sprint 2), #121 (SA-33, SA-34 : résultats du banc LLM sur GPU T4, travail de Skandar),
#176 (SA-89 : brouillon de préinscription conservé), #177 (SA-87 : règles d'orientation validées par un responsable),
#178 et #179 (SA-19 : formations et documents de l'ISB, de l'ISA et de 2I2S), #180 (SA-58 : chiffres absents des sources
retirés des réponses), #181 (SA-83 : vouvoiement et contraste), #182 ([message vocal](message-vocal.md)),
#183 ([suivi du candidat](suivi-candidat.md)), #184 ([lexique tunisien et Arabizi](dialecte.md)),
#147 (SA-28 : connexion du compte admin de démo), #157 et #158 (SA-9 : historique de `main` par sprint, fermeture
automatique des issues), #167 (SA-79 : écran du QCM du candidat).

## 2. Démo

Installation, comptes, préparation la veille et scénario en 10 étapes : [guide-pilote.md](guide-pilote.md), parties 1, 2
et 5. Deux points à ne pas oublier :

- créer un compte **responsable d'entretien** : lui seul peut accepter ou refuser un dossier après l'entretien ;
- jouer le scénario en entier la veille, avec le vrai modèle, sur la machine de la démo.

## 3. Limites connues

| # | Gravité | Limite | Piste |
|---|---|---|---|
| 1 | Élevée | L'ensemble vrai modèle + E5 + PostgreSQL n'a jamais été joué en entier : mémoire insuffisante sur le poste de développement | répéter la démo sur une machine avec plus de mémoire avant la soutenance |
| 2 | Élevée | Qualité de l'IA : `qwen2.5:3b` comprend 41 à 50 % des intentions en Arabizi selon le banc (`choix-llm.md`) ; notation humaine non faite | tester un modèle plus fort, faire la notation, puis LoRA |
| 3 | Élevée | Le RAG écarte mal les questions hors sujet : sur le jeu de test, aucune n'est rejetée au seuil actuel (0,65), car leurs scores ressemblent à ceux des bonnes réponses | depuis #180, un chiffre absent des sources est retiré de la réponse ; une affirmation fausse sans chiffre peut encore passer |
| 4 | Élevée | Aucune condition d'accès en base : l'orientation ne peut pas se prononcer (elle le dit depuis #174) | saisie par un responsable académique dans *Gestion → Règles* (#177) ; jamais inventées par l'équipe |
| 5 | Moyenne | Emails et relances codés (#183) mais jamais essayés avec un vrai fournisseur SMTP | choisir un fournisseur et remplir `SMTP_*` |
| 6 | Moyenne | Le responsable ne peut pas encore confirmer ni déplacer un rendez-vous (le candidat peut le déplacer ou l'annuler) | Sprint 4 |
| 7 | Moyenne | Pas d'écran pour les questions du QCM, les créneaux, les rôles, ni pour la demande d'équivalence côté candidat | Swagger en attendant (voir le guide) |
| 8 | Moyenne | `npm audit` signale une faille critique dans Next.js 14 | montée de version à tester à part |
| 9 | Faible | ISB : le site bloquait la lecture automatique en novembre ; il répond depuis le 01/01/2027 (13 formations lues, #178) mais peut se fermer à nouveau | demander un accord écrit à l'ISB |
| 10 | Faible | Limites de débit gardées en mémoire, par processus | stockage partagé si plusieurs processus |

## 4. Ce qui a bien marché / à améliorer

- **Bien** : une PR par tâche, CI obligatoire sur `develop` et `main`, `main` réduite à un commit par sprint
  (#157, règle *squash*).
- **Bien** : les parcours joués dans un navigateur ont trouvé de vrais défauts avant la fusion, par exemple un
  débordement mobile dans *Mon espace* (#173).
- **Bien** : les règles du projet ont tenu — l'IA ne prend aucune décision officielle (confirmation obligatoire
  des actions, tests dédiés), aucun frais ni date inventés (frais affichés tels que publiés).
- **À améliorer** : la charge a été inégale, et la plupart des écrans ont été fusionnés le 1er janvier, après la date
  prévue. SA-86 a été développée deux fois en parallèle (#164 et #170). Proposition : point d'avancement à mi-sprint,
  annonce dans l'issue avant de commencer une tâche, styles par écran pour limiter les conflits.

## 5. Livraison

Une fois SA-102 fusionnée et la démo jouée : PR `develop` → `main` en **squash** (« Sprint 3 — Intégration pilote »),
tag `v0.3.0-sprint3`, Release, puis rattachement de `develop` à `main` (PR avec commit de fusion), comme au
Sprint 2.
