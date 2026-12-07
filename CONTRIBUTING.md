# Contribuer à SmartCampus AI — contexte et règles du projet

Projet N°3 IA générative, IIT Sfax 2026-2027, Team 03 (4 membres). Chatbot agentique d'orientation
universitaire (IIT : Licence, Prépa, Ingénierie ; ISB) en français, dialecte tunisien et Arabizi,
texte ou audio, jusqu'à la préinscription, au QCM, au rendez-vous et au suivi.
Suivi des tâches sur Project Supervision (Visiora), tickets SA-xx.
Dépôt : https://github.com/MohamedTrikii/SmartCampus_IAGenProject

## Stack
- backend/ : FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16 + pgvector, Python 3.11
- frontend/ : Next.js 14 (App Router), TypeScript
- llm-eval/ : banc d'évaluation des LLM (FR / tunisien / Arabizi)
- LLM via API compatible OpenAI (Ollama en local), configuré dans .env
- IA à venir : LangGraph (agents), RAG pgvector, Whisper

## Documents de référence (à lire avant de modifier le domaine)
- docs/architecture.md : règles de communication entre composants
- docs/api.md : contrat API v1 (ne pas casser les routes existantes)
- docs/acteurs-processus.md : 6 processus métier et cycle de vie du dossier
- docs/modele-donnees.md : diagramme de classes
- backend/app/domain/workflow.py : SEULE façon de changer un statut (change_status)

## Règles
- Le frontend n'appelle que le backend (/api/v1). Jamais le LLM ni la base directement.
- Toute modification du schéma passe par une migration Alembic.
- L'IA ne prend jamais de décision officielle (acceptée / refusée / inscrit) : humain uniquement.
- Ne jamais inventer de données officielles (frais, moyennes, dates). Données à vérifier = TODO explicite.
- Le catalogue des formations vient AUTOMATIQUEMENT des sites officiels (backend/app/scraping, docs/synchro-catalogue.md) :
  on améliore l'extracteur (avec un test sur une page HTML réelle), on ne saisit pas les formations à la main.
- Chaque fonctionnalité a des tests pytest. Lancer `cd backend && pytest` avant de dire « terminé ».
- Messages de commit : `SA-xx: description`. Une branche par ticket : `feature/SA-xx-nom`, PR vers develop.
- Documentation, messages et commentaires en français. Rester cohérent avec le style du code existant.

## Commandes
- DB + LLM : `docker compose up -d db ollama`
- Backend : `cd backend && alembic upgrade head && python -m scripts.seed && uvicorn app.main:app --reload`
- Tests : `cd backend && pytest`
- Synchro du catalogue : `cd backend && python -m scripts.sync_sites --dry-run` (puis sans --dry-run)
- Frontend : `cd frontend && npm install && npm run dev`

## Flux Git et livraisons

```
feature/SA-xx-nom ──PR + relecture + CI──► develop ──(fin de sprint) PR──► main ──► tag v0.N.0-sprintN + Release
```

- **Backlog** : tableau GitHub Project « SmartCampus AI — Backlog » (colonnes Backlog → Todo → In Progress →
  In Review → Done), avec les mêmes numéros `SA-xx` que Project Supervision (Visiora), qui reste le suivi de l'encadrant.
  Une issue par tâche, rattachée à sa story (sous-issue), assignée à son responsable, avec une milestone par sprint
  (`Sprint 1`, `Sprint 2`…) et un label de domaine (`agent`, `rag`, `documents`, `évaluation`, `frontend`, `sécurité`, `infra`).
- **Cycle d'une tâche** : on passe l'issue en *In Progress* et on crée la branche ; on ouvre la PR avec
  `Closes #<numéro de l'issue>` dans la description (*In Review*) ; la fusion ferme l'issue (*Done*).
- **Branches protégées** : `main` et `develop` n'acceptent que des PR (pas de push direct ni de push forcé),
  avec 1 approbation d'un autre membre et la CI verte. Le relecteur est demandé automatiquement (`.github/CODEOWNERS`).
- **Branches de tâche** : `feature/SA-xx-nom`, créées depuis `develop`, courtes (1 à 3 jours), supprimées après fusion.
  Mettre sa branche à jour avec `develop` avant de demander la relecture (`git pull origin develop`).
- **Nouvelle issue** : modèles *User story*, *Tâche SA-xx* et *Anomalie* (onglet Issues → New issue).
  La fusion d'une PR dans `develop` ferme les issues « Closes #n » (workflow `issues-develop.yml`).
- **Fin de sprint** : `main` ne contient qu'un commit par sprint. PR `develop` → `main` intitulée
  `Sprint N — <objectif>` avec le modèle *livraison-sprint* (`?template=livraison-sprint.md`), fusionnée en
  **Squash and merge**, puis tag `v0.N.0-sprintN`, GitHub Release, et PR `main` → `develop` (merge commit) pour
  rattacher `develop`. Procédure complète, cérémonies, Definition of Ready / Done : [docs/scrum.md](docs/scrum.md).
- **Correctif urgent** : `hotfix/SA-xx-nom` créée depuis `main`, PR vers `main`, puis fusion de `main` dans `develop`.
- **Versions** : `v0.0.0-sprint0` (initialisation), `v0.1.0-sprint1` (socle technique), `v0.2.0-sprint2` (RAG, agent, services), etc.
