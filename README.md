<h1 align="center">🎓 SmartCampus AI</h1>
<p align="center"><b>Plateforme agentique d'orientation universitaire — en français, dialecte tunisien et Arabizi</b></p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white" alt="Python"/>
  <img src="https://img.shields.io/badge/FastAPI-SQLAlchemy%202%20·%20Alembic-009688?logo=fastapi&logoColor=white" alt="FastAPI"/>
  <img src="https://img.shields.io/badge/Next.js-14-000000?logo=nextdotjs&logoColor=white" alt="Next.js"/>
  <img src="https://img.shields.io/badge/PostgreSQL-16%20+%20pgvector-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL"/>
  <img src="https://img.shields.io/badge/LLM-Ollama%20·%20open--source-000000?logo=ollama&logoColor=white" alt="Ollama"/>
  <img src="https://img.shields.io/badge/Docker%20Compose-5%20services-2496ED?logo=docker&logoColor=white" alt="Docker"/>
  <a href="https://github.com/MohamedTrikii/SmartCampus_IAGenProject/actions/workflows/ci.yml"><img src="https://github.com/MohamedTrikii/SmartCampus_IAGenProject/actions/workflows/ci.yml/badge.svg?branch=develop" alt="CI"/></a>
</p>

<p align="center">Projet N°3 — IA générative — IIT Sfax 2026-2027 — Team 03</p>

Chatbot agentique qui oriente les futurs étudiants (Licence, Prépa, Ingénierie IIT, formations ISB, ISA,
2I2S, NAU) en français, dialecte tunisien et Arabizi, par texte ou audio, jusqu'à la préinscription,
le QCM, le rendez-vous d'entretien et le suivi. L'IA conseille ; **les décisions officielles restent humaines**.

## ✨ Points clés

- 💬 **Conversation sans compte** — session visiteur anonyme avec mémoire multi-tours, rattachée au compte à l'inscription (historique multi-appareils).
- 🌍 **Trois façons d'écrire** — français, dialecte tunisien et Arabizi, avec détection de la langue.
- 🔄 **Catalogue toujours à jour** — formations, frais et conditions synchronisés automatiquement depuis les sites officiels (iit.tn, isb.tn, isa.tn, 2i2s.tn, nau.tn) ; aucune donnée officielle inventée.
- 🤖 **LLM open-source local** — servi par Ollama (API compatible OpenAI), choisi grâce à un banc d'évaluation de 66 questions FR / tunisien / Arabizi.
- 🔐 **Comptes et rôles** — JWT + bcrypt, 6 rôles, droits par établissement.
- 📋 **Parcours candidat** — dossier piloté par une machine à états (préinscription → QCM → entretien → suivi).
- ✅ **Qualité** — tests `pytest` sans Docker ni internet (LLM et sites simulés), migrations testées en upgrade / downgrade, CI GitHub Actions.

```mermaid
flowchart LR
    U[Futur étudiant] --> WEB[Next.js 14<br/>chat · espace candidat]
    WEB --> API[FastAPI /api/v1<br/>auth · sessions · chat · catalogue]
    API --> LLM[Ollama<br/>LLM open-source]
    API --> PG[(PostgreSQL 16<br/>+ pgvector)]
    SCH[Scheduler] -- synchro --> SITES[Sites officiels<br/>IIT · ISB · ISA · 2I2S · NAU]
    SCH --> PG
```

Architecture détaillée : [docs/architecture.md](docs/architecture.md) · Contrat d'API : [docs/api.md](docs/api.md) · Choix du LLM : [docs/choix-llm.md](docs/choix-llm.md)

**Feuille de route** — Sprint 1 « Socle Technique » (9 → 22 nov. 2026) : architecture, base relationnelle, catalogue
synchronisé, sessions anonymes, authentification et rôles, intégration et évaluation du LLM. Sprints suivants :
orchestrateur multi-agents (LangGraph), RAG sur le corpus officiel, voix (Whisper), QCM, rendez-vous et tableaux de bord.

## Arborescence

```
smartcampus-ai/
├── demarrer.bat / .ps1    # lancement en un clic (Windows)
├── arreter.bat / .ps1     # arrêt en un clic (Windows)
├── docker-compose.yml     # db (PostgreSQL 16 + pgvector), ollama, backend, scheduler, frontend
├── docker-compose.gpu.yml # option GPU NVIDIA pour Ollama
├── .env.example           # variables d'environnement commentées (copier en .env)
├── data/
│   └── catalogue.json     # corrections MANUELLES du catalogue (verrouillées), monté en lecture seule
├── docs/                  # architecture, contrat API, processus métier, modèle de données, synchro, choix LLM
│   └── diagrammes/        # cas d'utilisation (PlantUML), états et classes
├── backend/               # FastAPI + SQLAlchemy 2 + Alembic (Python 3.11)
│   ├── app/
│   │   ├── api/           # routes : sessions, auth, catalogue, chat, admin
│   │   ├── core/          # configuration, sécurité (JWT, bcrypt, rôles)
│   │   ├── db/            # modèles ORM (socle + workflows métier), session
│   │   ├── domain/        # machine à états des dossiers (change_status)
│   │   ├── llm/           # client LLM compatible OpenAI, détection de langue
│   │   └── scraping/      # synchronisation automatique depuis iit.tn, isb.tn, isa.tn, 2i2s.tn, nau.tn
│   ├── alembic/           # migrations
│   ├── scripts/           # seed, import_catalogue, sync_sites, scheduler, purge_sessions
│   └── tests/             # pytest (SQLite en mémoire, LLM simulé, sites simulés)
├── frontend/              # Next.js 14 (App Router, TypeScript) : chat, connexion, inscription, mon espace
├── llm-eval/              # banc d'évaluation des LLM FR / tunisien / Arabizi
└── .github/               # CI GitHub Actions, modèle de Pull Request
```

> 📘 **Installer et utiliser la version pilote** (candidat, responsable, démo) : [docs/guide-pilote.md](docs/guide-pilote.md)

## Lancer le projet en un clic (Windows)

Double-cliquer sur **`demarrer.bat`** (ou `.\demarrer.ps1` dans PowerShell). Le script démarre Docker Desktop si
besoin, crée `.env`, construit et lance les 5 services, attend le backend, synchronise le catalogue s'il est vide,
puis ouvre http://localhost:3000.

| Commande | Effet |
|---|---|
| `demarrer.bat` | LLM réel si le modèle de `.env` est installé dans Ollama, sinon LLM simulé |
| `demarrer.bat -Fake` | LLM simulé : réponses instantanées, pour montrer l'interface |
| `demarrer.bat -Modele qwen2.5:3b` | LLM réel avec ce modèle (téléchargé si absent ; sur CPU : ~7 s par réponse en 3B, plusieurs minutes en 7B) |
| `demarrer.bat -Gpu` | GPU NVIDIA pour Ollama (`docker-compose.gpu.yml`) |
| `demarrer.bat -Voix` | message vocal dans le chat, en français et en tunisien ([docs/message-vocal.md](docs/message-vocal.md)) |
| `demarrer.bat -Rag` | installe le modèle E5 : le chat cite les documents officiels (environ 2 Go de mémoire en plus) ; sans cette option, il répond sans sources |
| `demarrer.bat -Synchro` | relance la synchronisation du catalogue depuis les sites officiels |
| `demarrer.bat -Arreter` | arrête les services (données conservées) |
| **`arreter.bat`** | arrête tous les services (données conservées) — même effet que `demarrer.bat -Arreter` |
| `arreter.bat -Supprimer` | arrête et supprime les conteneurs pour libérer la mémoire (données conservées) |
| `arreter.bat -Docker` | arrête aussi Docker Desktop (libère toute la mémoire du PC) |

Compte admin de démo pour Swagger (http://localhost:8000/docs) : `ADMIN_EMAIL` / `ADMIN_PASSWORD` de `.env`.

## Démarrage rapide (développement, sans le script)

Prérequis : Docker Desktop, Python 3.11+, Node 20+.

```bash
cp .env.example .env                       # puis changer JWT_SECRET
docker compose up -d db ollama              # PostgreSQL publié sur le port 5433 du poste
docker compose exec ollama ollama pull qwen2.5:3b

cd backend
python -m venv .venv && source .venv/bin/activate   # Windows : .venv\Scripts\activate
pip install -r requirements.txt
alembic upgrade head
python -m scripts.seed
python -m scripts.sync_sites --dry-run     # rapport de synchro sans rien écrire (puis sans --dry-run)
uvicorn app.main:app --reload              # http://localhost:8000/docs

cd ../frontend
npm install && npm run dev                 # http://localhost:3000
```

Tout en Docker : `docker compose up -d --build` (frontend :3000, backend :8000).

Tests backend : `cd backend && pytest` (SQLite en mémoire, LLM et sites simulés : ni Docker ni internet).

## Conventions Git

- Branches : `main` (stable, protégée) ← `develop` (intégration) ← `feature/SA-xx-description`
- Une branche par ticket Project Supervision ; Pull Request vers `develop`, relue par au moins 1 membre
- Commits : `SA-xx: description` (relie le commit au ticket)
- `develop` → `main` en fin de sprint, après la revue : `main` = un commit par sprint, tag `v0.N.0-sprintN` + Release

## Scrum

| | |
|---|---|
| 📋 Tableau (backlog, sprint courant, kanban, roadmap) | [Project « SmartCampus AI — Scrum »](https://github.com/users/MohamedTrikii/projects/7) |
| 🏁 Sprints | [Milestones](https://github.com/MohamedTrikii/SmartCampus_IAGenProject/milestones) · [Releases](https://github.com/MohamedTrikii/SmartCampus_IAGenProject/releases) |
| 📐 Cérémonies, Definition of Ready / Done, livraison | [docs/scrum.md](docs/scrum.md) |
| 📦 Incréments livrés | `git log --oneline main` |

## Definition of Done

Un ticket est terminé quand :

1. le code est mergé dans `develop` via une PR relue ;
2. `cd backend && pytest` passe et la CI est verte (tests, migrations, build frontend) ;
3. toute modification du schéma a sa migration Alembic (upgrade **et** downgrade testés) ;
4. les nouveaux endpoints apparaissent dans Swagger (`/docs`) et dans `docs/api.md` ;
5. aucune donnée officielle inventée (frais, dates, conditions) ; aucun secret commité ;
6. le ticket est passé en *In review* sur Project Supervision.

> Le catalogue des formations est **synchronisé automatiquement** depuis les sites officiels
> (service `scheduler`, toutes les `SYNC_INTERVAL_HOURS`). Voir `docs/synchro-catalogue.md`.
