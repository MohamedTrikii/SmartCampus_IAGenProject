# Architecture de l'agent IA (SA-61)

Ce document fixe comment le chatbot passe d'une simple conversation (Sprint 1) à un **agent** qui consulte le
catalogue, applique les règles des responsables, cherche dans les documents officiels (RAG) et accompagne les
démarches (préinscription, rendez-vous, entretien). Code : `backend/app/agent/`.

## 1. Contraintes

| Contrainte | Conséquence pour l'architecture |
|---|---|
| Petit modèle local : qwen2.5:3b sur CPU, environ 7 s par appel (mesure du Sprint 1) | chaque appel LLM coûte cher : le moins d'appels possible par message, nombre de tours borné |
| Français, tunisien, Arabizi | un seul LLM qui comprend et répond ; pas de chaîne de classifieurs par langue |
| L'IA ne prend aucune décision officielle | les actions passent par des outils du backend, avec confirmation du candidat et contrôles de rôle |
| Ne rien inventer (frais, moyennes, dates) | les faits viennent des outils (catalogue, règles, documents), jamais de la mémoire du modèle |
| Les briques arrivent pendant le sprint (RAG, documents, services) | ajouter une capacité = ajouter un outil, sans toucher au graphe |
| Tests sans GPU ni réseau (CI) | le graphe reçoit le LLM et les outils en paramètres : testable avec un faux LLM |

## 2. Options étudiées

| Option | Principe | Avantages | Inconvénients | Verdict |
|---|---|---|---|---|
| A. Prompt enrichi (Sprint 1) | tout le contexte dans le prompt, une réponse | 1 seul appel LLM, simple | le prompt grossit avec le catalogue et les documents ; aucune action possible | insuffisant |
| B. Routeur d'intentions + chaînes fixes | un classifieur choisit un parcours écrit à la main | prévisible | un parcours par cas, rigide face aux messages mélangés (« nheb prepa w kaddech el frais ? ») | trop rigide |
| **C. Agent unique avec outils (boucle bornée)** | le LLM répond ou demande des outils ; le backend les exécute et renvoie les résultats | 1 appel si aucun outil n'est utile ; ajout d'une capacité = un outil ; actions contrôlées par le backend | dépend de la capacité du modèle à appeler des outils (à mesurer, voir § 7) | **retenu** |
| D. Plusieurs agents (superviseur + spécialistes) | un agent répartit le travail entre des agents orientation, RAG, démarches | séparation nette des rôles | 2 à 4 appels LLM par message au minimum : 15 à 30 s sur notre matériel | trop lent pour ce sprint |

**Choix : option C, implémentée avec LangGraph** (déjà prévu dans la stack du projet).

- LangGraph décrit l'agent comme un graphe d'états explicite : les nœuds, les transitions et les arrêts sont
  lisibles et testables un par un, contrairement à une boucle cachée dans une bibliothèque.
- On n'utilise que le cœur de LangGraph (`StateGraph`). Les appels au LLM passent par **notre** client
  (`app/llm/client.py`) : un seul client pour tout le projet, compatible avec Ollama et toute API OpenAI, avec le
  mode `fake` des tests.
- Si un sprint suivant a besoin de spécialistes (option D), on remplacera un nœud par un sous-graphe sans changer
  l'API.

## 3. Le graphe

```mermaid
stateDiagram-v2
    [*] --> agent
    agent --> tools : le LLM demande des outils
    agent --> [*] : réponse finale
    tools --> agent : résultats renvoyés au LLM
    tools --> [*] : action à confirmer par le candidat
```

| Nœud | Rôle |
|---|---|
| `agent` | appelle le LLM avec la conversation et les schémas des **outils autorisés pour ce rôle**. Le LLM répond au candidat ou demande un ou plusieurs outils. |
| `tools` | exécute chaque appel via l'exécuteur (registre SA-67, contrôles SA-63) et ajoute les résultats à la conversation. Une **action** (qui crée ou modifie des données) n'est pas exécutée : l'agent s'arrête et demande la confirmation du candidat. |

**Arrêts garantis** :
- réponse sans appel d'outil ;
- action en attente de confirmation ;
- après `AGENT_MAX_STEPS` tours d'outils (3 par défaut), le LLM est rappelé **sans outils** et doit répondre ;
- `recursion_limit` de LangGraph en filet de sécurité.

**État** (`AgentState`) : messages au format OpenAI (system, user, assistant avec `tool_calls`, tool), nombre de
tours, trace des outils appelés (pour le journal), action en attente, réponse, modèle et latence cumulée.

Coût : **1 appel LLM** quand aucun outil n'est utile (comme au Sprint 1), **2 appels** pour une question qui
demande une recherche (outil puis réponse).

## 4. Les outils

Le LLM ne touche jamais la base : il demande un outil, le backend décide.

| Catégorie | Exemples | Exécution |
|---|---|---|
| Lecture | `search_programs`, `get_program`, `evaluate_orientation` (règles SA-83), recherche documentaire (RAG) | immédiate, résultat renvoyé au LLM |
| Action | `create_preregistration`, `book_appointment` | **jamais directe** : confirmation explicite du candidat, puis exécution par le service métier (`change_status()` pour les statuts) |
| Décision officielle | accepter, refuser, inscrire | **aucun outil** : réservée aux responsables humains |

Chaque outil déclare (registre SA-67) : un nom, une description pour le LLM, un schéma de paramètres validé
(pydantic), les rôles autorisés, sa catégorie (lecture ou action). Le LLM ne voit que les outils de son rôle :
un visiteur anonyme ne voit pas les outils réservés aux candidats connectés.

**Déclarer un outil** (registre `app/agent/registry.py`, un module par domaine dans `app/agent/tools/`) :

```python
class SlotParams(BaseModel):
    slot: str = Field(description="Créneau choisi, ex. 2026-12-10 10:00")

@REGISTRY.tool("book_appointment", "Réserve un rendez-vous d'orientation", params=SlotParams,
               kind=ToolKind.action, roles=SIGNED_IN,
               confirmation="Je réserve le créneau du {slot} : confirmez-vous ?")
def book_appointment(context: ToolContext, params: SlotParams):
    ...  # appelle le service métier (SA-75) avec context.db et context.user
```

- `roles` : `EVERYONE` (par défaut, visiteurs compris), `SIGNED_IN` (comptes connectés) ou un ensemble de rôles.
- Une action sans `confirmation` est refusée au démarrage. Ses paramètres sont validés avant de poser la question.
- Les erreurs (outil inconnu, rôle non autorisé, paramètres invalides, outil en panne) sont renvoyées au LLM sous
  forme de message, pour qu'il corrige ou réponde sans l'outil : la conversation n'échoue pas.
- Configuration : `AGENT_DISABLED_TOOLS` (liste JSON) coupe un outil sans toucher au code.
  `GET /api/v1/agent/tools` (admin, direction, responsables) liste les outils, leur catégorie, leurs rôles, leurs
  paramètres et s'ils sont activés.

Outils disponibles (consultation ouverte aux visiteurs ; entretien réservé aux comptes connectés) :

| Outil | Ticket | Rôle |
|---|---|---|
| `list_institutions` | SA-67 | établissements couverts |
| `search_programs` | SA-65 | formations par établissement, niveau, mot-clé (sans casse ni accents), 10 au plus |
| `get_program` | SA-65 | détail d'une formation ; **frais officiels seulement**, toujours présentés comme indicatifs ; codes proches proposés si le code est faux |
| `evaluate_orientation` | SA-66 | applique les règles des responsables au profil : questions à poser, éligibilité par formation (avec la raison officielle), frais après remise ; retient le profil dans la conversation |
| `start_interview` | SA-79 | **action** (`SIGNED_IN`) : démarre ou reprend un entretien interactif après confirmation du candidat (« Je lance votre entretien… Confirmez-vous ? »), sélectionne/génère les questions et renvoie la question en cours |
| `submit_interview_answer` | SA-79 / SA-80 | enregistre la réponse, gère la relance si réponse brève, avance à la question suivante et génère le rapport à la fin. Pas de confirmation à chaque réponse : il n'écrit que le message du candidat, dans une session qu'il a confirmée |
| `get_interview_status` | SA-79 | consulte la progression de l'entretien en cours ou le bilan généré |

À venir : recherche dans les documents officiels (RAG, SA-53/54), préinscription et rendez-vous dans le chat (SA-76, en catégorie action).

## 5. Mémoire

- **Courte** : les `CHAT_HISTORY_WINDOW` derniers messages, comme au Sprint 1.
- **Longue** : le profil du candidat (section, moyenne, intérêts…) dans `conversations.memory["profile"]`. À chaque
  appel, `evaluate_orientation` fusionne ce que le candidat vient de dire avec ce qui est déjà retenu (la nouvelle
  réponse l'emporte) : le candidat n'a pas à tout répéter. Le profil ne contient que des informations scolaires,
  aucune donnée d'identité (règle n°7 de l'architecture). Les questions manquantes viennent des règles
  `required_info` des responsables (SA-83).

**Parcours d'orientation** (SA-66, consigne `app/agent/prompts.py`) : appeler `evaluate_orientation` → s'il reste
des questions, poser seulement la première → sinon proposer au plus 3 formations éligibles en expliquant pourquoi,
donner la raison officielle pour une formation non éligible → finir par l'avertissement « pré-orientation ».

## 6. Intégration dans l'API

- L'API ne change pas : `POST /chat/messages` garde son contrat (`docs/api.md`). Depuis SA-62, la route lance le
  graphe avec les outils autorisés pour l'identité (visiteur, candidat…) et la conversation en cours.
- Prompt système : consignes du chat, contexte officiel (catalogue), règles des responsables, consignes
  d'utilisation des outils (`app/agent/prompts.py`), langue du candidat. Le catalogue reste dans le prompt : si le
  modèle n'appelle pas d'outil, il garde les mêmes informations qu'au Sprint 1.
- **Question d'information** (frais, durée, documents, débouchés…) : l'agent n'est pas appelé, la réponse vient directement
  des extraits officiels (`app/services/direct_answer.py`, `docs/rag-recherche-reponse.md` § 11). L'agent garde les
  démarches, l'orientation personnelle, l'entretien en cours, l'action à confirmer et la conversation.
- Réponse vide, illisible ou en boucle (`app/llm/quality.py`) : un nouvel essai sans outils, puis un message fixe qui invite
  à reformuler. Le 503 est réservé à une vraie panne du modèle.
- Seuls le message du candidat et la réponse finale sont enregistrés (avec la latence totale) ; les échanges avec
  les outils ne sont pas rejoués dans l'historique.
- Une action en attente est gardée dans `conversations.memory["pending_action"]` (exécution après accord, § 6 bis).
- **Repli** : `AGENT_ENABLED=false` revient au chat du Sprint 1. Si le modèle refuse les outils (Ollama répond 400
  pour un modèle sans support des outils), le même message est rejoué sans outils. Si le LLM est injoignable : 503,
  rien n'est enregistré.
- Sans outil disponible (`NoTools`), l'agent se comporte exactement comme le chat du Sprint 1.
- LangGraph installe `langsmith`, mais aucune donnée n'est envoyée : le traçage LangSmith ne s'active qu'avec des
  variables `LANGSMITH_*`, que le projet ne définit pas.

## 6 bis. Sécurité des actions (SA-63)

```mermaid
sequenceDiagram
    actor C as Candidat
    participant B as Backend
    participant L as LLM
    C->>B: « réserve-moi lundi 10h »
    B->>L: conversation + outils autorisés
    L-->>B: demande book_appointment(slot)
    B->>B: contrôles (rôle, outil activé, paramètres) · journal « pending_confirmation »
    B-->>C: « Je réserve le lundi 10h : confirmez-vous ? » (rien n'est exécuté)
    C->>B: « ey behi »
    B->>B: le BACKEND reconnaît l'accord · refait tous les contrôles · exécute · journal « confirmed »
    B->>L: « le candidat a confirmé, résultat : … »
    L-->>C: « C'est réservé pour lundi 10h. »
```

- **L'accord est reconnu par le backend, pas par le LLM** (`app/agent/security.py`) : réponse courte (5 mots au
  plus) faite uniquement de mots d'accord en français, tunisien, Arabizi ou arabe (« oui », « d'accord », « ey »,
  « behi », « mrigel », « نعم », « باهي »…). Dans le doute (« oui mais c'est combien ? »), l'action n'est **pas**
  exécutée.
- Refus (« non », « la », « laisse tomber », « لا »…), autre sujet, ou plus de **10 minutes** : l'action est
  abandonnée. Une action n'est jamais exécutée deux fois (elle est retirée de la mémoire dès la réponse).
- Au moment d'exécuter, **tous les contrôles sont refaits** : le rôle a pu changer (déconnexion), l'outil a pu être
  coupé (`AGENT_DISABLED_TOOLS`), et les arguments stockés ne sont pas une source de confiance.
- Les décisions officielles restent impossibles : les services appelés par les outils passent par
  `change_status()` avec l'acteur `agent_ia`, que `workflow.py` exclut de toute acceptation, refus ou inscription.
- Limites : 3 appels d'outils au plus par étape (les suivants sont ignorés), arguments de 2 000 caractères au plus,
  `AGENT_MAX_STEPS` étapes par message.
- **Journal** (`agent_tool_calls`) : chaque appel avec le rôle, l'outil, les arguments, un résumé du résultat et son
  statut (`executed`, `refused`, `invalid`, `error`, `pending_confirmation`, `confirmed`, `cancelled`, `expired`).
  Consultable par l'admin et la direction : `GET /api/v1/agent/tool-calls`. Si le LLM tombe en panne après une
  confirmation, tout est annulé (rien n'est enregistré) et le candidat peut redire « oui ».

## 7. Risques et mesures

| Risque | Mesure |
|---|---|
| Un modèle de 3B appelle mal les outils (mauvais nom, JSON invalide) | les appels mal formés sont ignorés (`parse_tool_calls`) et l'erreur est renvoyée au LLM ; **fiabilité à mesurer sur qwen2.5:3b dans SA-62** avec un jeu de questions, puis décider d'un modèle plus grand ou d'une API distante si besoin |
| Latence (environ 7 s par appel sur CPU) | 1 à 2 appels par message dans le cas courant, plafond `AGENT_MAX_STEPS` |
| L'agent déclenche une action non voulue | catégorie « action » = confirmation obligatoire ; contrôles de rôle et validation des paramètres côté backend (SA-63) |
| Le LLM invente une information | les faits viennent des outils ; le prompt impose de citer l'outil ou de dire « je ne sais pas » |

## 8. Découpage du travail

| Ticket | Contenu | Dépend de |
|---|---|---|
| SA-61 | ce document, graphe LangGraph, client LLM avec outils | — |
| SA-67 | registre des outils : déclaration, rôles, catégories, configuration | SA-61 |
| SA-62 | branchement du graphe dans `/chat/messages`, mesure sur qwen2.5:3b | SA-61, SA-67 |
| SA-63 | sécurité : rôles, validation, confirmation des actions, journal | SA-62 |
| SA-65 | outils catalogue (`search_programs`, `get_program`) | SA-67 |
| SA-66 | parcours d'orientation : profil en mémoire + `evaluate_orientation` | SA-65 |
| autres membres | outil de recherche documentaire (RAG), outils préinscription et rendez-vous, entretien | leurs services, puis une déclaration dans le registre |

Pour ajouter un outil, un membre écrit son service (testé), puis le déclare dans le registre (SA-67). Le graphe
ne change pas.
