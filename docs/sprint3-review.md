# Sprint 3 « Intégration pilote » — revue de sprint

**Période** : 14 → 27 décembre 2026 (dates de `repartition-sprint3.md`, encore marquées « à confirmer ») ·
**Équipe** : Team 03 · **Dépôt** : https://github.com/MohamedTrikii/SmartCampus_IAGenProject

**Objectif du sprint** : livrer une version pilote utilisable de bout en bout. Le candidat discute avec l'agent
sans compte, s'identifie si besoin, consulte les formations, se préinscrit et réserve un rendez-vous ; le
responsable gère les documents, le catalogue et les dossiers.

**Verdict** : objectif **partiellement atteint**. Le parcours conversationnel (chat avec sources, connexion
progressive, confirmation des actions, orientation) est livré et testé. Le backend des rendez-vous et du suivi de
l'index est prêt. Les écrans du catalogue, de la préinscription, des rendez-vous et de la gestion documentaire ne
sont pas encore dans `develop` : leurs pages affichent « en attente ».

**Qualité mesurée sur `develop` (27/12/2026)** : 410 tests `pytest` verts ; 49 tests `vitest` (frontend,
`src/lib`) ; CI verte sur chaque PR fusionnée (backend, migrations PostgreSQL 16 + pgvector, frontend tests +
build).

## 1. État des 13 tâches et preuves

Règle appliquée (Definition of Done) : une tâche est **faite** quand sa PR est fusionnée dans `develop`, CI verte et
relue. Une PR ouverte ou un écran « en attente » ne compte pas comme fait.

État au 27/12/2026 : **3 faites**, **5 en cours** (travail fusionné ou PR ouverte), **5 sans livraison** dans le dépôt.

| Story | Tâche | Responsable | État | Preuve ou reste à faire |
|---|---|---|---|---|
| SA-82 Discuter sans compte | SA-83 Interface de conversation | Mohamed | ✅ | #146 (réponses avec sources), #155 (Réessayer, erreurs claires, mobile), #156 (Confirmer / Annuler) |
| | SA-84 Connexion progressive et reprise | Mohamed | ✅ | #153 : `app/agent/account.py`, `tests/test_connexion_progressive.py` |
| SA-85 Formations et recommandations | SA-86 Pages catalogue et tarifs | Yassine | ⬜ | page `/formations` « en attente » |
| | SA-87 Orientation personnalisée | Mohamed | ✅ | #150 : `/orientation`, frais affichés tels que publiés (indicatifs) |
| SA-88 Préinscription et rendez-vous | SA-89 Formulaire de préinscription | Yassine | ⬜ | page `/preinscription` « en attente » ; API prête depuis le Sprint 2 |
| | SA-90 Réservation des rendez-vous | Yassine | ⬜ | page `/rendez-vous` « en attente » ; API prête : #159 (liste), #161 (création, PR ouverte) |
| SA-92 Documents officiels | SA-93 Interface de gestion documentaire | Skandar | 🟡 | route de publication #149 ; écran `/gestion/documents` à faire |
| | SA-94 Suivi de la base vectorielle | Skandar | 🟡 | route `GET /rag/status` #160 ; écran à faire |
| SA-95 Catalogue et dossiers | SA-96 Gestion formations et tarifs | Ibrahim | 🟡 | PR #151, CI verte, à ré-approuver |
| | SA-97 Suivi des candidats | Ibrahim | 🟡 | PR #152, CI verte, à ré-approuver |
| SA-99 Intégration et validation | SA-100 Connecter interfaces, backend et IA | Mohamed | 🟡 | #146, #148 (menu par rôle, garde de page), #154 (script de démo), #159, #160 ; #161 et #162 ouvertes ; reste à brancher les écrans à venir |
| | SA-101 Tester les parcours complets | Skandar | ⬜ | dépend des écrans ; aucun test de parcours dans le dépôt |
| | SA-102 Version pilote et guide | Ibrahim | ⬜ | `docs/demo.md` existe (script de démo) ; guide pilote à faire |

Travail hors tâches du sprint, fusionné pendant la période : #145 (SA-57, SA-58 : jeu de test et réglages de la
recherche RAG, reliquat du Sprint 2), #121 (SA-33, SA-34 : résultats du banc LLM sur GPU T4, travail de Skandar),
#147 (SA-28 : connexion du compte admin de démo), #157 et #158 (SA-9 : historique de `main` par sprint, fermeture
automatique des issues).

## 2. Scénario de démo (5 minutes)

Préparation : `docker compose up -d db ollama`, puis dans `backend/` : `alembic upgrade head` et
`python -m scripts.demo --publier` (voir `docs/demo.md`).

1. **Visiteur sans compte**, page *Discuter* : poser une question sur une formation de l'IIT → réponse avec les
   sources officielles sous la bulle.
2. Écrire « nheb na3mel préinscription » → l'agent explique qu'un compte est nécessaire, sans demander de donnée
   personnelle ; boutons *Se connecter* / *Créer un compte*.
3. Se connecter avec le compte candidat de démo → retour dans **la même conversation**, qui apparaît dans
   *Mon espace*.
4. Demander une action (ex. créer la préinscription) → l'agent propose, les boutons **Confirmer / Annuler**
   apparaissent avec leur délai ; rien n'est exécuté sans confirmation.
5. Page *Orientation* : saisir un profil → formations accessibles, frais tels que publiés par le site.
6. **Swagger** (`/docs`, *Authorize* en admin) : `GET /rag/status` (passages consultables, documents à indexer),
   `POST /rag/documents/{id}/unpublish` puis `publish`.
7. Si #161 est fusionnée : `POST /availability-slots` en admin, puis `GET /availability-slots` en candidat
   (le responsable n'apparaît pas).

## 3. Limites connues

| # | Gravité | Limite | Piste |
|---|---|---|---|
| 1 | Élevée | Écrans candidat SA-86, SA-89, SA-90 non livrés : le parcours « préinscription → rendez-vous » ne se fait pas encore à l'écran (seulement par le chat ou l'API) | priorité du Sprint 4 ; les API existent |
| 2 | Élevée | Aucune règle d'éligibilité en base : l'orientation présente toutes les formations comme accessibles | saisie des vraies conditions par un responsable académique (`/rules`) ; jamais inventées par l'équipe |
| 3 | Moyenne | Le parcours complet E5 + LLM + PostgreSQL n'a pas tourné sur le poste de développement (mémoire insuffisante, Docker arrêté) ; le script de démo n'a été exécuté qu'en tests | répétition de la démo sur une machine avec plus de mémoire avant la soutenance |
| 4 | Moyenne | Le candidat de démo ne peut réserver un créneau qu'avec un dossier `prete_entretien`, atteint après le QCM | prévoir le parcours QCM dans la démo, ou le montrer par l'API |
| 5 | Moyenne | Report et annulation d'un rendez-vous (`PATCH /appointments/{id}`) non faits | Sprint 4 |
| 6 | Faible | `npm run build` échoue parfois en local par manque de mémoire ; la CI le vérifie à chaque PR | — |
| 7 | Faible | Les créneaux de démo ignorent les jours fériés | sans impact hors démo |

## 4. Ce qui a bien marché / à améliorer

- **Bien** : une PR par tâche, CI obligatoire sur `develop` et `main`, `main` réduite à un commit par sprint
  (#157, règle *squash*). La fermeture automatique des issues à la fusion ratait certains « Closes #n » : corrigée
  par #158, à vérifier à la prochaine fusion qui en contient (#151 ou #152).
- **Bien** : les règles du projet ont tenu — l'IA ne prend aucune décision officielle (confirmation obligatoire
  des actions, tests dédiés), aucun frais ni date inventés (frais affichés tels que publiés).
- **À améliorer** : la charge a été inégale et une grande partie des écrans est arrivée en fin de sprint ou pas
  encore ; les PR empilées et les conflits sur `globals.css` ont fait tomber des approbations. Proposition :
  point d'avancement à mi-sprint, styles par écran (fichiers CSS séparés) pour limiter les conflits.

## 5. Livraison

Une fois les PR approuvées fusionnées : PR `develop` → `main` en **squash** (« Sprint 3 — Intégration pilote »),
tag `v0.3.0-sprint3`, Release, puis rattachement de `develop` à `main` (PR avec commit de fusion), comme au
Sprint 2.
