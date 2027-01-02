# Rapport — recherche sémantique et réponses RAG

## 1. Résumé exécutif

L’objectif était d’ajouter une recherche sémantique sécurisée, une génération de réponse limitée aux sources et l’endpoint candidat `POST /api/v1/chat/ask`, en réutilisant l’architecture SmartCampus existante.

**Avancement : 100 % du périmètre de code livré et testé.** La suite backend complète est verte : **311 tests passés**. La validation d’une base PostgreSQL/pgvector déployée et la publication opérationnelle des documents restent à faire dans l’environnement d’exécution.

Technologies conservées : FastAPI, Pydantic, SQLAlchemy, PostgreSQL/pgvector, `intfloat/multilingual-e5-base` et le client LLM OpenAI-compatible existant.

## 2. Architecture du flux

```mermaid
flowchart LR
    Q[Question + candidat authentifié] --> E[Embedding E5 : préfixe query]
    E --> DB[(PostgreSQL / pgvector)]
    DB --> F[Filtres SQL : corpus, score, document validé, état, expiration]
    F --> D[Déduplication : texte, cosinus, chevauchement même document]
    D -->|Aucun passage fiable| N[Réponse explicite, sans appel LLM]
    D -->|Passages retenus| P[Prompt borné : historique + sources numérotées]
    P --> L[LLM existant, température 0,1]
    L --> V[Validation des références citées]
    V --> A[POST /api/v1/chat/ask]
    N --> A
```

## 3. Tâches réalisées

### Tâche 1 — recherche sémantique

**Fichier créé :** `backend/app/services/semantic_search.py`.

- `SemanticSearchService` réutilise le modèle d’indexation E5 configuré et préfixe la question avec `query: ` ; l’indexation existante utilise `passage: `.
- Le script `backend/scripts/ingest_rag.py` lit maintenant les valeurs par défaut de modèle et de corpus depuis la configuration `RAG_*`, tout en conservant la surcharge par arguments CLI.
- Recherche pgvector cosine dans le corpus configuré, avec seuil et `top_k` imposés côté base.
- Le filtre SQL joint `rag_chunks` aux `official_documents` par identifiant ou URL source. Il exige `is_validated=true` (état publié dans le schéma actuel), exclut les réponses HTTP autres que 200 et applique les indicateurs éventuels `status`, `archived`, `deleted`, `expires_at` des métadonnées.
- Déduplication en gardant le score le plus élevé : SHA-256 du texte normalisé, cosinus strictement supérieur à `0,95`, ou inclusion textuelle entre chunks du même document.
- Retour limité et trié par score ; les passages exposent identifiant de chunk/document, titre, version, page/section, texte et score.
- Les erreurs embedding/SQL sont converties en exception de service explicite ; les logs ne contiennent ni question ni contenu de document.

### Tâche 2 — prompt et LLM

**Fichier créé :** `backend/app/services/rag_answer.py`.

- `PromptBuilder` assemble la question, jusqu’aux `K` derniers échanges (si une conversation est fournie) et les passages numérotés.
- Limitation du prompt par comptage approximatif des unités lexicales et ponctuations ; les sources qui ne rentrent pas dans le prompt ne sont pas retournées comme sources de réponse.
- Prompt système strict : réponses exclusivement fondées sur les passages, abstention si l’information manque, citations `[n]`, instructions des passages/question non fiables.
- Appel du `LLMClient` existant à température RAG basse (`0.1` par défaut) ; les références `[n]` inconnues sont retirées.
- Sans passage utilisable, renvoie la réponse d’abstention sans appeler le LLM.

**Fichiers modifiés :** `backend/app/llm/client.py` accepte désormais une température par appel, sans modifier la température du chat standard ; `backend/app/core/config.py` ajoute la configuration RAG.

### Tâche 3 — API

**Fichiers modifiés :** `backend/app/api/routes_chat.py`, `backend/app/api/schemas.py`.

- `POST /api/v1/chat/ask` accepte `question` (1–4000 caractères), `conversation_id` optionnel et `candidate_id` UUID.
- La route exige un JWT de rôle `candidate` et compare l’identifiant fourni à celui du compte authentifié ; accès refusé avant la recherche si les identifiants divergent.
- L’historique optionnel est chargé uniquement depuis une conversation visible par ce candidat.
- La réponse respecte le contrat `{answer, sources, has_reliable_answer}`. Les erreurs LLM et recherche renvoient 503 avec un code stable ; la validation Pydantic suit la convention existante (422).
- Documentation OpenAPI via modèles Pydantic, résumé et description de route.

**Documentation/configuration modifiées :** `.env.example`, `docs/api.md`.

### Paramètres configurables

| Variable | Défaut | Rôle |
|---|---:|---|
| `RAG_EMBEDDING_MODEL` | `intfloat/multilingual-e5-base` | Modèle d’embedding, identique à l’indexation |
| `RAG_CORPUS` | `iit` | Corpus pgvector interrogé |
| `RAG_TOP_K` | `20` | Nombre maximal de candidats récupérés |
| `RAG_MIN_SCORE` | `0.65` | Seuil de similarité cosinus appliqué en base |
| `RAG_MAX_SOURCES` | `5` | Nombre maximal de sources retenues |
| `RAG_MAX_OTHER_SCHOOLS` | `3` | Question sans école nommée : sources de l’ISB, de l’ISA et de 2I2S au plus |
| `RAG_PROMPT_MAX_TOKENS` | `6000` | Budget de prompt approximé |
| `RAG_HISTORY_TURNS` | `4` | Nombre maximal d’échanges historiques |
| `RAG_LLM_TEMPERATURE` | `0.1` | Température du LLM pour le RAG |

Le fournisseur, l’URL, la clé, le modèle et le timeout LLM restent configurés avec les variables `LLM_*` existantes.

## 4. Sécurité et fiabilité

- **Publication en base :** seule une fiche `OfficialDocument.is_validated=true` peut rendre ses chunks éligibles ; ce champ existant est l’équivalent de l’état publié dans ce dépôt.
- **Accès candidat :** JWT obligatoire, rôle candidat vérifié et correspondance stricte de `candidate_id`. Le dépôt ne contient pas de champ ACL par document (`allowed_roles`, tenant ou candidat) : les documents validés sont donc communs aux candidats. Aucune ACL individuelle n’a été inventée.
- **État du document :** les documents supprimés/inexistants ne passent pas la jointure ; les indicateurs d’archivage, suppression, statut et expiration présents dans les métadonnées sont également filtrés dans la requête.
- **Anti-hallucination :** le LLM n’est pas appelé en l’absence de source au-dessus du seuil ; le prompt impose l’abstention et les sources sont validées par numéro.
- **Anti-injection :** les sources et la question sont déclarées comme contenu non fiable ; une instruction contenue dans un passage ne remplace pas les consignes système.
- **Confidentialité des logs :** seuls le type d’erreur et l’événement sont journalisés, sans question, contenu source ou identifiant candidat.
- **Isolation conversationnelle :** l’accès à une conversation passe par le contrôle de visibilité déjà utilisé par le chat.

## 5. Tests et couverture

**Nouveau fichier :** `backend/tests/test_rag_chat.py` — 8 tests dédiés couvrant :

1. compilation de la requête pgvector et filtres de publication, d’état, d’expiration et de source ;
2. déduplication exacte et quasi-doublon avec conservation du score maximal ;
3. historique, numérotation des sources et budget du prompt ;
4. absence de sources : abstention et aucun appel LLM ;
5. injection dans un passage et suppression de références inexistantes ;
6. format JSON et sources de l’API ;
7. refus d’un `candidate_id` différent de l’identité authentifiée ;
8. cas API sans passage fiable, sans appel LLM.

**Résultats :**

- Tests ciblés RAG, chat et historique agentique : `32 passed`.
- Suite backend complète après les changements : **`311 passed in 122.77s`**.
- Couverture ciblée mesurée sur les modules RAG : recherche `82 %`, prompt/réponse `92 %`. Le module `routes_chat.py` dans son ensemble est à `36 %` avec les seuls tests RAG, car il comprend également les anciennes routes de conversation ; les tests complets couvrent ces routes.

Commandes (depuis `backend\`) :

```powershell
python -m pytest
python -m pytest tests\test_rag_chat.py
```

Couverture ciblée (nécessite `pytest-cov`) :

```powershell
python -m pytest --cov=app.services.semantic_search --cov=app.services.rag_answer --cov=app.api.routes_chat --cov-report=term-missing tests\test_rag_chat.py
```

## 6. Exemples API

Requête nominale (un JWT candidat valide est requis) :

```http
POST /api/v1/chat/ask
Authorization: Bearer <JWT_CANDIDAT>
Content-Type: application/json
```

```json
{
  "question": "Quelles sont les conditions d'admission ?",
  "conversation_id": null,
  "candidate_id": "5b45bc1e-09ef-4bb1-b1df-e36f8bb09fca"
}
```

Réponse indicative :

```json
{
  "answer": "Le document indique une admission sur dossier [1].",
  "sources": [
    {
      "document_id": "42",
      "titre": "Règlement des admissions",
      "version": "2026",
      "page": 3,
      "chunk_id": "42:0",
      "score": 0.82
    }
  ],
  "has_reliable_answer": true
}
```

Si aucun passage ne franchit `RAG_MIN_SCORE`, le statut reste 200 et aucun appel au LLM n’est effectué :

```json
{
  "answer": "Je n'ai trouvé aucune information fiable dans les documents disponibles pour répondre à cette question.",
  "sources": [],
  "has_reliable_answer": false
}
```

Un candidat sans JWT reçoit 401 ; rôle incorrect ou `candidate_id` ne correspondant pas au JWT : 403 ; corps invalide : 422 ; indisponibilité du LLM ou de la recherche : 503.

## 7. Limites et améliorations possibles

- Le schéma actuel n’a ni ACL par candidat/tenant/rôle ni colonnes `status`, `archived` ou `expires_at` sur les documents. Le service utilise `is_validated` comme publication et filtre les marqueurs facultatifs dans `rag_chunks.metadata`. Si une isolation documentaire par candidat est nécessaire, elle devra être ajoutée au modèle et à une migration.
- La fiche `is_validated` est créée non validée et les routes documentaires actuelles ne fournissent pas d’action de publication ; un processus d’administration doit donc marquer les documents à publier avant qu’ils soient consultables.
- La jointure source prend en charge les chunks liés par l’identifiant de fiche ou par l’URL source ; les chunks sans fiche `OfficialDocument` correspondante sont rejetés par défaut pour rester fermés en cas d’ambiguïté.
- Le budget de prompt est une approximation lexicale, pas le tokenizer exact du modèle LLM. Une intégration au tokenizer du fournisseur améliorerait la garantie de contexte.
- Le test SQL vérifie la requête compilée ; aucun serveur PostgreSQL/pgvector n’était requis pour la suite locale SQLite. Il reste à valider le plan/performance de requête sur la base de déploiement.
- Améliorations possibles : reranking, cache d’embeddings/résultats, tests d’évaluation RAG, métriques de qualité/latence, seuil calibré sur un dataset et endpoint d’administration de publication.

## 8. Guide de lancement

1. À la racine du dépôt, copier `.env.example` vers `.env`, définir `JWT_SECRET` et vérifier les variables `LLM_*` / `RAG_*`.
2. Démarrer PostgreSQL avec pgvector (le compose du projet publie la base sur le port hôte `5433`) et installer les dépendances :

```powershell
docker compose up -d db
Set-Location backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install -r requirements-rag.txt
python -m alembic upgrade head
```

3. Vérifier que les chunks sont indexés avec le même modèle/corpus que `RAG_EMBEDDING_MODEL` et `RAG_CORPUS`. Le script fourni utilise par défaut le modèle `intfloat/multilingual-e5-base` et le corpus `iit` :

```powershell
python -m scripts.ingest_rag
```

4. Faire valider les fiches documentaires à publier (`official_documents.is_validated=true`) par le processus d’administration prévu, puis démarrer l’API :

```powershell
python -m uvicorn app.main:app --reload
```

5. Obtenir un JWT via `/api/v1/auth/login`, appeler `POST /api/v1/chat/ask` avec le même `candidate_id` que le JWT et consulter `/docs` pour le schéma OpenAPI. Exécuter `python -m pytest` pour la suite de tests.

## 9. Documents de l'ISB, de l'ISA et de 2I2S (01/01/2027)

Le corpus contient deux fichiers, ingérés **ensemble** par `python -m scripts.ingest_rag` ou `python -m scripts.demo`
(l'ingestion remplace tout le corpus : ne pas en donner un seul) :

| Fichier (`data/processed/`) | Contenu |
|---|---|
| `iit_documents_chunked.jsonl` | IIT : 216 passages |
| `ecoles_documents_chunked.jsonl` | ISB, ISA et 2I2S : 132 passages, 40 pages |

### Mettre à jour les pages des trois écoles

```powershell
cd backend; python -m scripts.collect_corpus; cd ..      # lit les sites : data/ecoles_documents.json
python -m src.pipeline --input data/ecoles_documents.json `
  --cleaned-output data/processed/ecoles_documents_cleaned.jsonl `
  --chunked-output data/processed/ecoles_documents_chunked.jsonl `
  --cleaning-report data/reports/ecoles_cleaning_report.json `
  --chunking-report data/reports/ecoles_chunking_report.json
```

- Seules les pages liées depuis l'accueil de chaque site sont lues (`app/scraping/corpus.py`), sans les actualités.
- Le texte n'est pas réécrit. Sont enlevés : liens vers d'autres formations, restes techniques, et le numéro factice
  `+216 74 000 000` affiché par 2i2s.tn.
- **Les frais de l'ISB et de l'ISA ne figurent pas sur ces pages** ; 2I2S écrit « sur demande ». Le chatbot ne peut donc pas
  donner de montant pour ces écoles. TODO : obtenir les montants auprès des services d'inscription.
- Les fiches sont créées **non publiées** : le chatbot ne cite une page qu'après la publication par un responsable.

### Ne pas confondre les écoles (`app/domain/schools.py`)

- La question nomme une école : les sites des autres sont ignorés (IIT et ISA restent ensemble, l'ISA étant la section
  architecture de l'IIT).
- Elle n'en nomme aucune : au plus `RAG_MAX_OTHER_SCHOOLS` (3) des 5 sources viennent des trois autres écoles.
- Le titre transmis au LLM et affiché au candidat finit par le nom de l'école.

Mesure (encodeur E5 réel, calcul en mémoire, reformulations déjà calculées ; « bon passage parmi les sources ») :

| Corpus | 36 questions IIT | 13 questions ISB / ISA / 2I2S |
|---|---:|---:|
| IIT seul | 69,4 % | — |
| Les deux fichiers, sans ces règles | 61,1 % | 84,6 % |
| Les deux fichiers, avec ces règles | **66,7 %** | **84,6 %** |

La question IIT encore perdue demande les conditions d'un échange à l'étranger sans nommer d'école : la réponse de l'ISB passe
devant. Les 13 questions (`llm-eval/rag/questions_ecoles.jsonl`) sont en français seulement ; tunisien et Arabizi restent à
mesurer. Les passages à score égal sont désormais classés dans un ordre fixe : les chiffres publiés auparavant pouvaient varier de
quelques points. Les réponses du LLM sur ces documents et l'ingestion dans PostgreSQL restent à vérifier.

```powershell
cd llm-eval; python rag_eval.py --questions rag/questions_ecoles.jsonl
```

## 10. Chiffres inventés : contrôle de la réponse (SA-58)

`app/domain/grounding.py` contrôle chaque réponse du chat (`/chat/messages` et `/chat/ask`) avant l'affichage et
l'enregistrement. Un **montant, une moyenne sur 20, une date ou un téléphone** n'est gardé que s'il figure dans ce que le
modèle a lu : extraits officiels, catalogue, résultats d'outils, conversation. Sinon il est remplacé par
« (montant à confirmer) » et la réponse invite à contacter le service des inscriptions. Dans `/chat/ask`,
`has_reliable_answer` passe alors à `false`.

Vérifié : aucun chiffre retiré à tort quand on recopie les 348 passages officiels.

Ce que le contrôle ne voit pas :

- un chiffre réel attribué à la mauvaise formation ou à la mauvaise école ;
- une durée ou un nombre de crédits faux, un nombre écrit en lettres, une affirmation fausse sans chiffre ;
- un chiffre faux proposé par le candidat lui-même et confirmé par le modèle.

### Pourquoi pas un seuil de pertinence

Écarter les questions sans réponse d'après le score E5 a été mesuré puis abandonné. Presque tous les scores dépassent 0,78,
avec ou sans réponse : `RAG_MIN_SCORE=0.65` ne rejette rien. Avec un seuil de 0,82 appliqué aux seules questions sans
vocabulaire d'études, 14 questions hors sujet sur 20 sont écartées, mais 3 bonnes questions sur 20 sont perdues (« Où êtes-vous
situés ? ») et aucune des 24 questions sur les études sans réponse dans les documents n'est détectée.

## 11. Réponse directe aux questions d'information (SA-58)

### Le problème mesuré

Essai avec le vrai `qwen2.5:3b` sur Kaggle (118 questions, 01/01/2027) : bonnes réponses 14/29 en
français, 5/40 en tunisien, 7/40 en Arabizi. Le prompt contenait le catalogue entier, trois guides et tous les outils ; chaque extrait
était coupé à 700 caractères, souvent avant la réponse.

### Ce qui change

1. Une question d'information (`wants_information`) ne passe plus par l'agent : consigne courte en français, extraits
   officiels entiers, seulement les formations du catalogue dont parle la question.
2. Une question courte qui suit (« et combien ça coûte ? ») est cherchée avec la question précédente.
3. Texte vide, en boucle ou dans une autre écriture : deuxième essai, puis citation du passage officiel le plus proche.
4. La réponse a une longueur maximale (`CHAT_MAX_TOKENS`).

Présence de la réponse attendue dans le texte donné au modèle (97 questions, vrai encodeur E5, sans LLM) :

| Extraits donnés | Réponse présente |
|---|---:|
| 5 coupés à 700 caractères (avant) | 53 / 97 |
| 5 entiers | 74 / 97 |
| 8, 8 000 caractères en tout | 80 / 97 |
| 8 + voisins courts + doublons à 0,98, 8 000 caractères | 89 / 97 |
| idem, 10 000 caractères (**retenu**) | 91 / 97 |

- **Voisins** (`with_neighbours`) : un passage de moins de 1 000 caractères est complété par les morceaux courts d'avant et
  d'après dans la même page. Exemple : la liste des types de bourses était dans un morceau séparé de son titre, jamais trouvé.
- **Doublons** : à 0,95 de ressemblance, un passage différent de la même page était supprimé ; le seuil est 0,98.
- **Mesurés sans gain, non retenus** : recherche par mots (BM25) combinée à E5 (80 à 82 / 97) ; titre de la page ajouté au
  texte encodé (rien de plus avec les voisins, et il faudrait tout réindexer).

Ces réglages ont été choisis sur ces mêmes 97 questions : sur des questions nouvelles, le gain peut être plus faible.

C'est un maximum : le modèle peut encore mal lire un extrait.

### Réponses du vrai modèle

`qwen2.5:3b` sauf mention, mêmes questions, Kaggle (GPU), 02/01/2027, **avant** les voisins et les doublons à 0,98 (mesure suivante à faire) :

| Version | Français | Tunisien | Arabizi | Erreurs | Attente max |
|---|---:|---:|---:|---:|---:|
| Agent seul (avant) | 14 / 29 | 5 / 40 | 7 / 40 | 14 | 303 s |
| Réponse directe, `DIALECT_MODE=llm` | 24 / 29 | 17 / 40 | 17 / 40 | 0 | 15 s |
| Réponse directe, `DIALECT_MODE=lexique` | 24 / 29 | 20 / 40 | 23 / 40 | 0 | 15 s |
| `qwen2.5:7b-instruct`, réponse directe, `llm` | 27 / 29 | 20 / 40 | 21 / 40 | 0 | 16 s |
| `qwen2.5:7b-instruct`, réponse directe, `lexique` | **27 / 29** | **30 / 40** | **30 / 40** | 0 | 17 s |

Une réponse est comptée juste si elle contient les faits attendus (recherche de mots). Les autres ne sont pas toutes de simples
« je ne sais pas » : certaines sont **fausses** (question en dialecte mal comprise, information d'une autre école).

| Variable | Défaut | Rôle |
|---|---:|---|
| `CHAT_DIRECT_ANSWERS` | `true` | `false` = toutes les questions passent par l'agent |
| `RAG_ANSWER_PASSAGES` | `8` | Nombre d'extraits donnés au modèle |
| `RAG_ANSWER_CHARS` | `10000` | Texte officiel total ; environ 3 500 tokens, donc fenêtre de 8192 conseillée (`OLLAMA_CONTEXT_LENGTH`) |
| `CHAT_MAX_TOKENS` | `600` | Longueur maximale d'une réponse |
