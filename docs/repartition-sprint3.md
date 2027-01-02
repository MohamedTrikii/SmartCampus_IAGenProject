# Répartition du travail — Sprint 3 « Intégration pilote »

Équipe : **Mohamed TRIKI**, **Skandar Soussi**, **Ibrahim Ben Abdallah**, **Yassine Koubaa**.

**Objectif du sprint** : livrer une version pilote utilisable de bout en bout. Le candidat discute avec l'agent
sans compte, s'identifie si besoin, consulte les formations, se préinscrit et réserve un rendez-vous. Le
responsable gère les documents, le catalogue et les dossiers. Le backend des Sprints 1 et 2 existe déjà : ce sprint
consiste surtout à **construire les écrans** (Next.js) et à **les brancher sur `/api/v1`**.

Dates : du 14/12 au 27/12/2026 (TODO : à confirmer au sprint planning). Suivi : milestone **Sprint 3** et
itération *Sprint 3 — Intégration pilote* du tableau GitHub.

## 1. Qui est responsable de quoi

Le principe est le même qu'au Sprint 2 : chacun réalise les écrans des services qu'il a codés, ce qui lui permet
de corriger lui-même le backend si un écran révèle un manque.

| Membre | Tâches | Domaine |
|---|---|---|
| **Mohamed TRIKI** | SA-83, SA-84, SA-87, SA-100 | conversation, connexion progressive, orientation, intégration générale |
| **Yassine Koubaa** | SA-86, SA-89, SA-90 | catalogue et tarifs, préinscription, rendez-vous |
| **Skandar Soussi** | SA-93, SA-94, SA-101 | gestion documentaire, suivi de l'indexation, tests des parcours |
| **Ibrahim Ben Abdallah** | SA-96, SA-97, SA-102 | administration du catalogue, suivi des candidats, version pilote et guide |

Relectures croisées : Mohamed ↔ Yassine (parcours candidat), Skandar ↔ Ibrahim (dashboard responsable).

## 2. Détail des tâches

### Epic SA-81 — Interface candidat

**Story SA-82 — Discuter avec l'agent sans compte puis s'identifier si nécessaire**

| Tâche | Responsable | Contenu | Routes utilisées |
|---|---|---|---|
| SA-83 Interface de conversation | Mohamed | chat plein écran : bulles, saisie, état « l'agent réfléchit », sources du RAG affichées sous la réponse, confirmation des actions proposées par l'agent, erreurs lisibles (LLM indisponible) | `POST /sessions`, `POST /chat/messages`, `POST /chat/ask` |
| SA-84 Connexion progressive et reprise du dialogue | Mohamed | l'agent demande la connexion seulement quand une démarche l'exige ; après connexion ou inscription, la conversation invitée est rattachée au compte et reprend au même endroit ; liste des conversations dans *Mon espace* | `/auth/*`, `GET /chat/conversations`, `GET /chat/conversations/{id}/messages` |

**Story SA-85 — Consulter les formations, les tarifs et les recommandations**

| Tâche | Responsable | Contenu | Routes utilisées |
|---|---|---|---|
| SA-86 Pages catalogue et tarifs | Yassine | liste filtrable (établissement, niveau), fiche formation (conditions, frais, matières), lien vers la source officielle ; une donnée absente s'affiche « non communiquée », jamais une valeur inventée | `GET /institutions`, `GET /programs`, `GET /programs/{code}`, `GET /programs/{code}/courses` |
| SA-87 Orientation personnalisée | Mohamed | formulaire de profil (bac, moyenne, préférences) ou passage par le chat ; recommandations expliquées, avec lien vers la fiche formation ; rappel que la décision finale est humaine | `POST /orientation/evaluate`, outils de l'agent |

**Story SA-88 — Soumettre sa préinscription et choisir un rendez-vous**

| Tâche | Responsable | Contenu | Routes utilisées |
|---|---|---|---|
| SA-89 Formulaire de préinscription | Yassine | formulaire en étapes (identité, diplôme, choix de formation), brouillon enregistré, récapitulatif, soumission, suivi de la référence dans *Mon espace* | `POST /applications`, `GET /applications`, `GET /applications/{reference}`, `POST /applications/{reference}/submit` |
| SA-90 Réservation des rendez-vous | Yassine | choix d'un créneau libre, confirmation, liste de mes rendez-vous | `POST /appointments` ; **à ajouter côté backend** : liste des créneaux libres et de mes rendez-vous (n'existe pas encore) |

### Epic SA-91 — Dashboard de gestion pour le responsable

Toutes ces pages sont réservées aux rôles responsable / admin (garde côté frontend **et** contrôle côté backend,
déjà en place).

**Story SA-92 — Gérer les documents officiels et suivre leur indexation**

| Tâche | Responsable | Contenu | Routes utilisées |
|---|---|---|---|
| SA-93 Interface de gestion documentaire | Skandar | dépôt d'un PDF officiel (glisser-déposer), liste des documents, fiche d'un document | `POST /rag/documents`, `GET /rag/documents`, `GET /rag/documents/{id}` |
| SA-94 Suivi de la base vectorielle | Skandar | état d'indexation de chaque document (en attente, indexé, erreur + message), nombre de passages, date de mise à jour ; journal des synchronisations | `GET /rag/documents`, `GET /admin/catalog/sync-runs` ; **à ajouter côté backend** : `OfficialDocumentOut` ne renvoie aujourd'hui ni l'état d'indexation, ni le nombre de passages, ni l'erreur |

**Story SA-95 — Administrer le catalogue et suivre les dossiers des candidats**

| Tâche | Responsable | Contenu | Routes utilisées |
|---|---|---|---|
| SA-96 Écrans de gestion des formations et des tarifs | Ibrahim | consultation du catalogue synchronisé, bouton « lancer la synchronisation » (simulation puis réelle), journal des synchronisations, correction des matières d'une formation. **Règle du projet** : le catalogue vient automatiquement des sites officiels, l'écran ne sert pas à saisir des formations à la main | `GET /admin/catalog/sources`, `POST /admin/catalog/sync`, `GET /admin/catalog/sync-runs`, `PUT /programs/{code}/courses` |
| SA-97 Tableau de suivi des candidats | Ibrahim | liste des dossiers (préinscriptions, équivalences, entretiens) filtrable par statut et formation ; fiche dossier avec historique, rapport d'équivalence et rapport de compétences ; décision prise par le responsable | `GET /equivalences`, `.../history`, `.../reports`, `.../decision`, `GET /interviews/reports` ; **à ajouter côté backend** : liste des préinscriptions pour le responsable et changement de statut via `workflow.change_status` |

### Epic SA-98 — Intégration générale et validation de la version pilote

**Story SA-99 — Intégrer et valider l'application Smart Campus**

| Tâche | Responsable | Contenu |
|---|---|---|
| SA-100 Connecter les interfaces au backend et à l'IA | Mohamed | client API unique (`src/lib/api.ts`), gestion du jeton et des erreurs, navigation commune, menu selon le rôle, variables d'environnement, CORS ; fusion des écrans de chacun sans régression |
| SA-101 Tester les parcours complets | Skandar | scénarios de bout en bout (Playwright) : visiteur → chat → compte → préinscription → rendez-vous ; responsable → document → indexation → réponse avec source ; rapport de tests avec captures |
| SA-102 Version pilote et guide de démarrage | Ibrahim | guide d'installation et d'utilisation (candidat, responsable), données de démonstration, tag `v0.3.0-sprint3`, préparation de la démo |

## 3. Dépendances et ordre conseillé

1. **SA-100 démarre en premier** (squelette commun : mise en page, menu, client API, garde de rôle), pour que
   chacun construise ses pages sur la même base. Livraison visée : 16/12.
2. Les trois ajouts backend (créneaux pour SA-90, état d'indexation pour SA-94, liste des préinscriptions pour
   SA-97) passent chacun par une PR dédiée avec tests pytest, avant l'écran correspondant.
3. SA-101 écrit ses scénarios dès le début, à partir des maquettes, puis les fait passer au fur et à mesure des fusions.
4. SA-102 se termine en dernier, une fois les parcours validés.

## 4. Rappels (Definition of Done)

- une branche par tâche `feature/SA-xx-nom`, PR vers `develop`, « Closes #n », relue par un autre membre ;
- `cd backend && pytest` et `cd frontend && npm run build` verts, CI verte ;
- le frontend n'appelle que `/api/v1`, jamais le LLM ni la base ;
- aucune donnée officielle inventée (frais, moyennes, dates) : afficher « non communiquée » ou un TODO ;
- l'IA ne prend aucune décision officielle : accepter, refuser ou inscrire reste une action du responsable.
