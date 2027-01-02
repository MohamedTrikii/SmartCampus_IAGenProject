# Tests des parcours complets (SA-101)

Les parcours sont joués dans un vrai navigateur (Playwright) avec le vrai frontend compilé et le vrai backend.
Ils tournent dans la CI à chaque PR (job **parcours (Playwright)**, avec PostgreSQL 16 + pgvector).

## Parcours couverts

| Fichier (`frontend/e2e/`) | Parcours | Vérifie aussi |
|---|---|---|
| `candidat.e2e.ts` | visiteur → formations → chat → compte → préinscription → QCM → rendez-vous → décision | donnée absente affichée « non communiquée » ; compte demandé seulement pour une démarche ; conversation conservée après l'inscription ; soumission impossible sans consentement ; QCM fermé avant l'examen du dossier ; acceptation par une personne, visible par le candidat |
| `responsable.e2e.ts` | dépôt d'un PDF → indexation → publication → réponse du chat avec sa source | document jamais cité avant sa publication ni après son retrait |
| `ecrans.e2e.ts` | chaque écran ouvert avec chaque rôle (visiteur, candidat et 5 rôles du personnel) | aucune requête refusée, aucune erreur affichée, aucun débordement en 1200 et 375 px (SA-100) |
| `acces.e2e.ts` | pages protégées | visiteur envoyé à la connexion ; candidat refusé sur les pages de gestion |
| `interface.e2e.ts` | menu mobile, orientation, adresse inconnue | en-tête sur une ligne en 375 px ; aucune formation dite accessible sans condition saisie ; page 404 en français |

## Ce qui est simulé

- **LLM** : réponses déterministes. Les tests vérifient l'application, pas la qualité des réponses (voir `llm-eval/`
  et `docs/rag-recherche-reponse.md`).
- **Embeddings** : sac de mots à la place du modèle E5 (environ 2 Go). Le reste de la chaîne est réel : lecture du
  PDF, découpage, enregistrement, recherche, citation.
- **Données** : catalogue, comptes, document et créneau fictifs (`backend/tests/fixtures/catalogue_test.json`).

Le parcours avec le vrai LLM, E5 et PostgreSQL ensemble reste à jouer à la main avant la démo (`docs/demo.md`).

## Lancer les tests

Depuis `frontend/`, avec `backend/.venv` installé (sinon `E2E_PYTHON` = chemin de Python) :

```powershell
npm ci
npx playwright install chromium   # une seule fois ; inutile avec $env:E2E_CHANNEL="msedge"
npm run e2e                       # démarre et arrête lui-même le backend (8100) et le frontend (3100)
```

| Variable | Effet |
|---|---|
| `E2E_CHANNEL=msedge` | utilise Edge déjà installé |
| `E2E_DATABASE_URL` | base PostgreSQL + pgvector ; **vidée à chaque lancement**, son nom doit finir par `_e2e` |
| `E2E_CAPTURES=1` | refait les captures ci-dessous |

Sans `E2E_DATABASE_URL`, une base SQLite temporaire est créée : aucun Docker nécessaire, mais la requête pgvector
n'est alors pas vérifiée (la similarité est calculée en Python).

Le frontend est recompilé vers l'API de test : relancer `npm run build` avant un `npm start` habituel (`npm run dev`
n'est pas concerné). En cas d'échec dans la CI, le rapport, les captures et les traces sont joints à l'exécution.

## Rapport du 01/01/2027

Exécution locale (Windows, Edge, SQLite) : **4 tests sur 4 réussis**.

| Étape | Capture |
|---|---|
| Le chat demande un compte pour se préinscrire | ![Chat](tests-parcours/1-chat-connexion-demandee.png) |
| Récapitulatif et consentement | ![Préinscription](tests-parcours/2-preinscription-recapitulatif.png) |
| Le responsable examine le dossier | ![Dossier](tests-parcours/3-dossier-responsable.png) |
| QCM | ![QCM](tests-parcours/4-qcm.png) |
| Rendez-vous réservé | ![Rendez-vous](tests-parcours/5-rendez-vous.png) |
| Document publié et indexé | ![Documents](tests-parcours/6-documents.png) |
| Réponse du chat avec sa source | ![Source](tests-parcours/7-chat-avec-source.png) |

## Non couvert

Équivalences de diplôme, synchronisation des sites, connexion Google / Microsoft / Facebook / LinkedIn, audio, report
et annulation d'un rendez-vous (pas encore développés).
