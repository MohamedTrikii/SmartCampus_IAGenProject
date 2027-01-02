# Contrat API v1 — SmartCampus AI (SA-5)

Base URL : `http://localhost:8000/api/v1` — documentation interactive : `http://localhost:8000/docs`
(bouton **Authorize** : email dans `username`, mot de passe dans `password`).

Conventions : JSON `snake_case`, UUID, dates ISO 8601 UTC (voir `docs/architecture.md` §3).

Légende des accès :

| Symbole | Signification |
|---|---|
| 🌐 | public, sans identification |
| 👤 | visiteur (`X-Session-Id`) **ou** utilisateur connecté (`Authorization: Bearer <jwt>`) |
| 🔒 | JWT obligatoire (+ rôles indiqués) |

## Rôles

| Rôle (`role`) | Acteur du sujet | Périmètre |
|---|---|---|
| `candidate` | Candidat identifié | ses conversations, (plus tard) son dossier |
| `academic_iit` | Responsable académique IIT | catalogue IIT, dossiers IIT |
| `academic_isb` | Responsable académique ISB | catalogue ISB, dossiers ISB |
| `interviewer` | Responsable entretien | créneaux, RDV, entretiens |
| `direction` | Direction | consultation, tableaux de bord |
| `admin` | Administrateur plateforme | tout, gestion des rôles, synchronisation |

Le **visiteur anonyme n'est pas un rôle** : c'est une `visitor_session` sans utilisateur. Tout compte créé
via `/auth/register` reçoit le rôle `candidate` ; seul un `admin` peut changer un rôle.

## Format d'erreur (toutes les routes)

```json
{ "detail": "Formation introuvable", "code": "PROGRAM_NOT_FOUND" }
```

Validation (422) : `{"detail": "Données invalides", "code": "VALIDATION_ERROR", "errors": [{"field": "body.email", "message": "..."}]}`

| HTTP | Codes possibles |
|---|---|
| 400 | `SESSION_ID_MISSING`, `SESSION_ID_INVALID`, `UNKNOWN_INSTITUTION`, `UNKNOWN_SITE`, `BAD_REQUEST` |
| 401 | `NOT_AUTHENTICATED`, `INVALID_TOKEN`, `INVALID_CREDENTIALS`, `SESSION_EXPIRED` |
| 403 | `FORBIDDEN`, `OUT_OF_SCOPE` |
| 404 | `NOT_FOUND`, `USER_NOT_FOUND`, `PROGRAM_NOT_FOUND`, `CONVERSATION_NOT_FOUND`, `RULE_NOT_FOUND`, `PROVIDER_NOT_CONFIGURED`, `EQUIVALENCE_NOT_FOUND`, `DOCUMENT_NOT_FOUND`, `COURSE_NOT_FOUND`, `REPORT_NOT_FOUND`, `INTERVIEW_SESSION_NOT_FOUND`, `APPLICATION_NOT_FOUND` |
| 409 | `EMAIL_ALREADY_USED`, `PROGRAM_CODE_ALREADY_USED`, `INVALID_TRANSITION`, `EQUIVALENCE_NOT_EDITABLE`, `INTERVIEW_NOT_ACTIVE`, `APPLICATION_PROGRAM_MISMATCH` |
| 413/415 | `DOCUMENT_TOO_LARGE`, `UNSUPPORTED_DOCUMENT`, `AUDIO_TOO_LONG`, `AUDIO_FORMAT` |
| 422 | `VALIDATION_ERROR`, `INVALID_RULE`, `PDF_ENCRYPTED`, `INVALID_DOCUMENT`, `INVALID_SOURCE_DOCUMENT`, `INVALID_COURSE_GRADE`, `TARGET_PROGRAM_REQUIRED`, `EQUIVALENCE_COURSES_REQUIRED`, `PROGRAM_CURRICULUM_MISSING`, `NO_SPEECH` |
| 429 | `RATE_LIMITED` (chat et connexion ; attendre `Retry-After` secondes) |
| 503 | `LLM_UNAVAILABLE`, `RAG_SEARCH_UNAVAILABLE`, `VOICE_DISABLED`, `STT_UNAVAILABLE` |

## Sprint 1 — endpoints implémentés

### Santé (SA-6)
| Méthode | Route | Accès | Réponse |
|---|---|---|---|
| GET | `/health` | 🌐 | `{"status":"ok"}` |

### Sessions visiteurs (SA-24)
| Méthode | Route | Accès | Corps / réponse |
|---|---|---|---|
| POST | `/sessions` | 🌐 | aucun corps, **aucune donnée personnelle** → `201 {"session_id","expires_at","user_id":null}` |
| GET | `/sessions/me` | `X-Session-Id` | → `{"session_id","expires_at","user_id"}` · 400 si absent/invalide · 401 si expirée |

### Authentification et rôles (SA-27)
| Méthode | Route | Accès | Corps / réponse |
|---|---|---|---|
| POST | `/auth/register` | 🌐 (+ `X-Session-Id` facultatif) | `{"email","password" (≥ 8),"full_name"}` → `201 UserOut` (rôle `candidate`). Si `X-Session-Id` est fourni, la session anonyme est **rattachée** au compte (historique conservé). 409 si email déjà utilisé. |
| POST | `/auth/login` | 🌐 | formulaire OAuth2 `username` (email), `password` → `{"access_token","token_type":"bearer"}` · 401 sinon · 429 après 10 échecs en une minute pour cet email |
| GET | `/auth/me` | 🔒 tous rôles | → `UserOut {"id","email","full_name","role","created_at","email_to_confirm"}` ; `email_to_confirm` : vrai si l'envoi d'emails est activé et l'adresse pas encore confirmée |
| POST | `/auth/password/forgot` | 🌐 | `{"email"}` → `202` et un lien par email (30 min, un seul usage) ; même réponse si le compte n'existe pas · 429 après 3 demandes en 15 min pour cet email · 503 `EMAIL_DISABLED` sans SMTP |
| POST | `/auth/password/reset` | 🌐 | `{"token","password" (≥ 8)}` → `204`, toutes les sessions ouvertes sont déconnectées · 400 `LINK_INVALID` |
| POST | `/auth/email/send-link` | 🔒 tous rôles | nouveau lien de confirmation → `202` · 429 et 503 comme ci-dessus |
| POST | `/auth/email/verify` | 🌐 | `{"token"}` (valable 3 jours) → `204` · 400 `LINK_INVALID` |
| PATCH | `/users/{id}/role` | 🔒 `admin` | `{"role"}` → `UserOut` · 403 pour les autres rôles · 404 si inconnu |

### Connexion avec Google / Microsoft / Facebook / LinkedIn (SA-82)
Navigation du navigateur (pas d'appel fetch, sauf la liste). Détails : [`connexion-sociale.md`](connexion-sociale.md).

| Méthode | Route | Accès | Description |
|---|---|---|---|
| GET | `/auth/oauth/providers` | 🌐 | fournisseurs configurés → `[{"name","label"}]` (vide si aucun) |
| GET | `/auth/oauth/{provider}/start?session_id=…` | 🌐 | `302` vers le fournisseur (+ cookie de nonce) · 404 `PROVIDER_NOT_CONFIGURED` |
| GET | `/auth/oauth/{provider}/callback?code&state` | 🌐 (appelé par le fournisseur) | `302` vers `{FRONTEND_URL}/connexion/oauth#token=<JWT>` ou `#error=<CODE>` ; crée le compte candidat ou retrouve le compte lié, rattache la session visiteur |

### Catalogue (SA-19)
| Méthode | Route | Accès | Description |
|---|---|---|---|
| GET | `/institutions` | 🌐 | IIT, ISB, ISA, 2I2S, NAU ; `id` sert au dépôt d'un document |
| GET | `/programs?institution=IIT&level=licence` | 🌐 | formations actives, filtres facultatifs (`level` : licence, prepa, ingenieur, master, autre) |
| GET | `/programs/{code}` | 🌐 | détail : conditions d'accès, frais (`is_official`), débouchés, `source_url`, `data_source`, `last_synced_at` · 404 |
| POST | `/programs` | 🔒 `admin`, `academic_iit`*, `academic_isb`* | création (saisie **manuelle**, verrouillée : `data_source=manual`) · 409 si code déjà utilisé |
| PUT | `/programs/{code}` | 🔒 idem* | mise à jour (les frais et conditions sont remplacés) · passe la formation en `manual` |
| GET | `/programs/{code}/courses` | 🌐 | matières officielles du programme (contenus, compétences, crédits, volume horaire) · 404 |
| PUT | `/programs/{code}/courses` | 🔒 idem* | remplace le programme officiel des matières de la formation |
| POST | `/programs/{code}/courses` | 🔒 idem* | ajoute une matière officielle au programme · `201` |
| DELETE | `/programs/{code}/courses/{id}` | 🔒 idem* | supprime une matière du programme · `204` |

\* un responsable IIT ne gère que les formations IIT, un responsable ISB que l'ISB (403 `OUT_OF_SCOPE` sinon) ;
les formations ISA, 2I2S et NAU ne sont modifiables que par `admin`.

### Synchronisation automatique du catalogue (SA-19)
| Méthode | Route | Accès | Description |
|---|---|---|---|
| GET | `/admin/catalog/sources` | 🔒 `admin`, `academic_iit`, `academic_isb`, `direction` | sites synchronisés (code, nom, URL) |
| POST | `/admin/catalog/sync?site=IIT&dry_run=true` | 🔒 `admin` | lance une synchronisation en tâche de fond → `202` ; `site` répétable (tous par défaut) ; 400 `UNKNOWN_SITE` |
| GET | `/admin/catalog/sync-runs?limit=20` | 🔒 `admin`, `academic_iit`, `academic_isb`, `direction` | journal : statut, statistiques par site, changements (avant/après), erreurs |

Voir `docs/synchro-catalogue.md`.

### Conversation (SA-35, SA-24, SA-27)
| Méthode | Route | Accès | Corps / réponse |
|---|---|---|---|
| POST | `/chat/messages` | 👤 | `{"message" (1–4000), "conversation_id"?, "input_mode"? ("text" par défaut, "audio" pour un texte dicté)}` → `{"conversation_id","message_id","reply","language","sources"?,"login_required"?,"pending_action"?}` (`fr`, `ar`, `tn`, `arabizi`) ; `sources` = `[{"ref","document_id","titre","version","page","section","url"?}]` (`url` = page ou PDF du site officiel, absent pour un PDF déposé), présent seulement si la réponse cite un document officiel `[n]` ; `login_required` (`preinscription`, `rendez_vous`, `entretien`, `suivi`), présent seulement pour un visiteur sans compte qui veut commencer cette démarche ; `pending_action` = `{"name","expires_at"}`, présent seulement quand la réponse est la question de confirmation d'une action de l'agent (l'interface affiche Confirmer / Annuler, qui envoient « Confirmer » / « Annuler » : le backend décide comme pour un « oui » / « non » tapé) · 503 `LLM_UNAVAILABLE` |
| POST | `/chat/ask` | 🔒 `candidate` | `{"question" (1–4000), "conversation_id"?, "candidate_id"?}` → `{"conversation_id","answer","sources","has_reliable_answer"}` ; sources issues de documents officiels validés ; question et réponse enregistrées dans la conversation ; `has_reliable_answer` faux si aucun passage n'est cité · 403 si `candidate_id` ≠ compte connecté · 503 `RAG_SEARCH_UNAVAILABLE` ou `LLM_UNAVAILABLE` |
| GET | `/chat/audio` | 🌐 | `{"enabled", "max_seconds"}` : l'interface n'affiche le micro que si `enabled` |
| POST | `/chat/audio/transcribe` | 👤 | fichier `file` (webm, ogg, wav, mp3, m4a ; 60 s et 5 Mo au plus) → `{"text", "language"}`. **Le texte n'est pas envoyé au chat** : le candidat le relit, puis l'envoie par `/chat/messages`. Ni le son ni le texte ne sont gardés. Même limite par minute que le chat · 413 `AUDIO_TOO_LONG` · 415 `AUDIO_FORMAT` · 422 `NO_SPEECH` · 503 `VOICE_DISABLED`, `STT_UNAVAILABLE` |
| GET | `/chat/conversations` | 👤 | conversations visibles (voir règles ci-dessous), plus récentes d'abord |
| PUT | `/chat/messages/{message_id}/feedback` | 👤 | avis sur une réponse : `{"value": "up" \| "down" \| null}` (`null` le retire) → `{"message_id","feedback"}` · 404 `MESSAGE_NOT_FOUND` si ce n'est pas une réponse d'une de ses conversations |
| GET | `/admin/chat-feedback?value=down&limit=50` | 🔒 `admin` | `{"up","down","items":[{"message_id","question","reply","language","model","feedback","feedback_at"}]}` : nombre d'avis et dernières réponses jugées, sans l'identité de l'auteur ; emails et longs numéros masqués dans la question |
| GET | `/chat/conversations/{id}/messages` | 👤 | historique ordonné (`feedback` : avis donné ou `null`) · 404 si la conversation n'est pas visible |

Règles de visibilité :

- **Visiteur anonyme** (session non rattachée) : uniquement les conversations de **sa** session.
- **Session rattachée à un compte** ou **JWT** : toutes les conversations de toutes les sessions du compte
  (un candidat retrouve son historique sur un nouvel appareil).
- **JWT + `X-Session-Id` non rattaché** : la session est rattachée au compte à ce moment-là.
- Avec un JWT sans session, `POST /chat/messages` crée automatiquement une session rattachée au compte.
- **Connexion progressive (SA-84)** : le visiteur discute sans compte. S'il veut commencer une démarche qui en exige un (préinscription, rendez-vous, QCM ou entretien, suivi du dossier ; détection en français, tunisien et Arabizi dans `app/agent/account.py`), la réponse porte `login_required` et le modèle l'explique sans demander de donnée personnelle. Une question d'information (« frais d'inscription ») ne déclenche rien. Après `POST /auth/register` avec `X-Session-Id`, ou à la première requête du chat envoyée avec la session et le JWT, la session et ses conversations sont rattachées au compte : la conversation reprend au même endroit (`/?c=<id>` côté interface) et apparaît dans *Mon espace*.
- `POST /chat/messages` consulte les documents officiels validés (SA-100) : extraits cherchés avant la réponse (`RAG_PRESEARCH`, question en dialecte reformulée en français) et outil `search_documents` de l'agent. Un numéro `[n]` qui ne correspond à aucun passage consulté est retiré de la réponse. Si la recherche est indisponible, le chat répond quand même, sans sources. Une question d'information est répondue directement avec ces extraits (`CHAT_DIRECT_ANSWERS`) ; si le modèle n'écrit rien d'utilisable, le passage officiel le plus proche est cité. Une question en tunisien, en Arabizi ou en arabe reçoit une réponse en français (`CHAT_DIALECT_REPLY`) ; `language` reste la langue du candidat.
- Une session déjà rattachée à un **autre** compte est refusée (403).
- Rétention : les sessions anonymes expirées sont purgées chaque jour (voir `docs/architecture.md` §6).

### Dossier de demande d'équivalence
Les routes sont réservées au candidat connecté pour créer et modifier son propre dossier. Les rôles
`admin`, `academic_iit` et `academic_isb` peuvent consulter et traiter les demandes dans leur périmètre.
Les responsables IIT/ISB ne peuvent consulter que les dossiers liés à une formation de leur établissement.

| Méthode | Route | Accès | Corps / réponse |
|---|---|---|---|
| POST | `/equivalences` | 🔒 `candidate` | `{"previous_institution","previous_diploma","target_program_id"?, "academic_path"?}` → `201` dossier `brouillon` avec référence `EQV-AAAA-xxxxxx` |
| GET | `/equivalences?status=&limit=50&offset=0` | 🔒 candidat / responsable | dossiers du candidat, ou dossiers visibles selon le rôle |
| GET | `/equivalences/{ref}` | 🔒 propriétaire / responsable | dossier, pièces et matières ; un autre candidat reçoit 404 |
| PATCH | `/equivalences/{ref}` | 🔒 propriétaire | corrige établissement, diplôme, formation visée ou parcours ; seulement en `brouillon` / `complement_demande` |
| POST | `/equivalences/{ref}/attachments` | 🔒 propriétaire | multipart `file` + `doc_type` (`releve_notes` ou `descriptif_matiere`) ; PDF texte, 10 Mo max → `201` dossier avec texte extrait et matières reconnues |
| GET | `/equivalences/{ref}/attachments/{id}` | 🔒 propriétaire / responsable | télécharge le PDF après contrôle d'accès |
| DELETE | `/equivalences/{ref}/attachments/{id}` | 🔒 propriétaire | retire une pièce du brouillon ou d'un dossier à compléter |
| POST | `/equivalences/{ref}/courses` | 🔒 propriétaire | ajoute une matière corrigée manuellement (`name`, `grade`, `max_grade`, `credits`, `hours`, `competencies`, `description`, pièce source facultative) |
| PATCH | `/equivalences/{ref}/courses/{id}` | 🔒 propriétaire | corrige les données extraites ou saisies ; une correction marque la matière comme corrigée manuellement (`extracted=false`) |
| DELETE | `/equivalences/{ref}/courses/{id}` | 🔒 propriétaire | retire une matière du brouillon ou d'un dossier à compléter |
| POST | `/equivalences/{ref}/status` | 🔒 propriétaire / responsable académique / `admin` | `{"status","comment"?}` ; changements validés par `workflow.py`, historisés dans `status_history`. Le refus requiert un commentaire |
| GET | `/equivalences/{ref}/history` | 🔒 propriétaire / responsable | historique chronologique des transitions du dossier et de ses rapports |
| POST | `/equivalences/{ref}/reports` | 🔒 propriétaire / responsable académique / `admin` | génère un rapport de pré-analyse au statut `a_examiner` (taux indicatif, scores par matière, matières manquantes) · `201` |
| GET | `/equivalences/{ref}/reports` | 🔒 propriétaire / responsable | liste les rapports de pré-analyse du dossier |
| GET | `/equivalences/{ref}/reports/{report_id}` | 🔒 propriétaire / responsable | détail d'un rapport de pré-analyse |
| POST | `/equivalences/{ref}/reports/{report_id}/decision` | 🔒 responsable académique / `admin` | `{"status" (valide, refuse), "comment"?, "finalize_request"?}` ; décision humaine uniquement via `workflow.py` |

L'extraction locale ne fait pas d'OCR : un PDF numérisé sans couche texte est accepté et conservé, mais les
matières doivent être saisies manuellement. La soumission exige au moins un relevé de notes et une matière.
Les pièces sont stockées dans `UPLOAD_DIR` (défaut `uploads/`, volume Docker `./uploads`).

### Préinscription (SA-74, SA-89, SA-97)
Un candidat connecté crée un brouillon, choisit une formation, puis donne un consentement distinct à la
sauvegarde des informations académiques avant leur persistance. Il confirme à nouveau le consentement au
moment de la soumission. Le changement de statut passe par `workflow.py` (`brouillon` → `soumise`, historisé).
Seul le propriétaire voit et soumet son dossier : un autre candidat reçoit 404. Le personnel habilité consulte
les dossiers non brouillons (dans son périmètre d'établissement pour `academic_iit` / `academic_isb`) et prend
les décisions via `/status`.

| Méthode | Route | Accès | Corps / réponse |
|---|---|---|---|
| POST | `/applications` | 🔒 `candidate` | `{"program_code"?}` (code du catalogue, ex. `IIT-LIC-INFO` ; ou `program_id`, pas les deux) → `201 {"id","reference" (PRE-AAAA-xxxxxx),"program_id","program_code","status":"brouillon"}` · 404 `PROGRAM_NOT_FOUND` (inconnue ou inactive) |
| GET | `/applications?status=&program_code=&limit=50&offset=0` | 🔒 `candidate` / personnel (`admin`, `direction`, `academic_iit`, `academic_isb`, `interviewer`) | dossiers du candidat, ou dossiers non brouillons dans le périmètre du personnel, plus récents d'abord ; filtres facultatifs `status`, `program_code` ; pagination `limit` (1–100) et `offset` |
| GET | `/applications/{ref}` | 🔒 propriétaire / personnel | dossier · 404 `APPLICATION_NOT_FOUND` · 403 `OUT_OF_SCOPE` |
| PATCH | `/applications/{ref}/program` | 🔒 propriétaire, statut `brouillon` | `{"program_code"}` (formation active obligatoire) · 404 / 409 `APPLICATION_PROGRAM_LOCKED` |
| GET | `/applications/{ref}/draft` | 🔒 propriétaire | informations académiques sauvegardées, version/date du consentement de brouillon et métadonnées des pièces |
| PATCH | `/applications/{ref}/draft` | 🔒 propriétaire, statut `brouillon` ou `complement_demande` | `{"consent_for_draft":true,"consent_text_version","academic"?}` ; version autorisée `projet-2027-02` requise avant la sauvegarde |
| GET | `/applications/{ref}/attachments` | 🔒 propriétaire / personnel dans son périmètre | métadonnées des pièces · 404 / 403 |
| POST | `/applications/{ref}/attachments` | 🔒 propriétaire, brouillon consenti ou complément demandé | multipart `doc_type` (`releve_notes`, `diplome`, `identite`, `photo`) et `file` ; PDF, PNG ou JPEG, 10 Mo maximum, 10 pièces par dossier · 409 `DRAFT_CONSENT_REQUIRED` / `ATTACHMENT_LIMIT_REACHED` · 413 · 415 · 422 `INVALID_DOCUMENT` / `PDF_ENCRYPTED` |
| GET | `/applications/{ref}/attachments/{id}` | 🔒 propriétaire / personnel dans son périmètre | téléchargement protégé · 404 / 403 |
| DELETE | `/applications/{ref}/attachments/{id}` | 🔒 propriétaire, statut `brouillon` ou `complement_demande` | retrait d'une pièce · 204 |
| GET | `/applications/{ref}/history` | 🔒 propriétaire / personnel | historique chronologique des transitions du dossier (`status_history`) · 404 / 403 |
| POST | `/applications/{ref}/status` | 🔒 `admin`, `academic_iit`, `academic_isb`, `interviewer` | `{"status","comment"?}` ; transitions validées par `workflow.py` (`candidate` et `direction` refusés en 403 `FORBIDDEN`). Le refus (`refusee`) exige un commentaire ; `entretien_planifie` exige un rendez-vous actif en base (409 `INVALID_TRANSITION`) |
| POST | `/applications/{ref}/submit` | 🔒 propriétaire | `{"program_code"?, "consent": true, "consent_text_version", "academic"?}` → dossier `soumise` ; `academic` (`{"current_level"?,"bac_section"?,"bac_year"?,"bac_average"?}`, déclaratif) complète le profil du candidat ; consentement de soumission et version autorisée requis · 422 sans consentement/version valide · 409 `APPLICATION_SUBMISSION_REJECTED` (pas de formation, statut incompatible) · 409 `APPLICATION_PROGRAM_LOCKED` (formation changée après soumission) |

La décision (acceptée, refusée, inscrit) reste humaine : elle passe par `/applications/{ref}/status`, réservée au personnel.

### Rendez-vous (SA-75, SA-100)
Un candidat dont le dossier est `prete_entretien` choisit un créneau libre. La réservation passe le dossier en
`entretien_planifie` par `workflow.py` et bloque le créneau. Les créneaux sont créés par les responsables
d'entretien (`interviewer`, ou `admin` pour le compte d'un responsable). Le candidat ne voit pas qui fera l'entretien.

| Méthode | Route | Accès | Corps / réponse |
|---|---|---|---|
| POST | `/availability-slots` | 🔒 `interviewer`, `admin` | `{"starts_at","ends_at","location"?,"interviewer_id"?}` : dates ISO 8601 **avec fuseau** (ex. `2027-01-05T09:00:00+01:00`, ramenées en UTC), `location` 200 caractères au plus (salle ou lien visio), `interviewer_id` réservé à l'admin (sinon le compte connecté) → `201 {"id","interviewer_id","starts_at","ends_at","location","is_booked"}` · 422 date sans fuseau · 400 `SLOT_INVALID` (fin avant le début, plus de 8 h) · 400 `SLOT_IN_PAST` · 403 (responsable pour un collègue) · 404 `INTERVIEWER_NOT_FOUND` (inconnu, inactif ou sans rôle d'entretien) · 409 `SLOT_OVERLAP` (chevauche un créneau du même responsable ; bout à bout accepté) |
| GET | `/availability-slots?limit=50` | 🔒 connecté | créneaux libres et à venir, du plus proche au plus lointain : `[{"id","starts_at","ends_at","location"}]` · `limit` de 1 à 200 (422 sinon) |
| GET | `/appointments` | 🔒 `candidate` | rendez-vous de tous ses dossiers, ordre chronologique : `[{"id","application_id","slot_id","starts_at","ends_at","location","status"}]` (`en_attente`, `confirme`, `reporte`, `annule`, `termine`) ; `reschedules_left` : changements de date encore possibles |
| POST | `/appointments` | 🔒 `candidate` | `{"application_id","slot_id"}` → `201` rendez-vous `en_attente` · 400 `APPOINTMENT_BOOKING_REJECTED` (dossier introuvable ou d'un autre candidat, pas `prete_entretien`, rendez-vous déjà actif, créneau introuvable, réservé ou passé) |
| PATCH | `/appointments/{id}` | 🔒 `candidate` | `{"slot_id"}` : nouvelle date, statut `reporte`, ancien créneau libéré · 404 `APPOINTMENT_NOT_FOUND` · 409 `SLOT_UNAVAILABLE` · 409 `APPOINTMENT_CHANGE_REJECTED` (2 reports déjà faits, rendez-vous commencé, annulé ou dossier déjà décidé) |
| POST | `/appointments/{id}/cancel` | 🔒 `candidate` | `{"reason"? (500)}` : statut `annule`, créneau libéré, dossier de retour à `prete_entretien` · mêmes erreurs |

### Documents officiels (SA-41, SA-42)
PDF officiels (règlements, calendriers, brochures) qui alimentent le corpus RAG. Fichiers rangés dans
`DOCUMENTS_DIR` (défaut `documents/`, volume Docker `official_documents_files` sur `/documents`), fiche dans
`official_documents`. La synchronisation télécharge aussi les PDF des sites officiels (`sync_pdf_document`,
SA-48 : robots.txt respecté, 10 Mio maximum, empreinte SHA-256 pour détecter un changement).

| Méthode | Route | Accès | Corps / réponse |
|---|---|---|---|
| POST | `/rag/documents` | 🔒 `admin` | multipart `file` (PDF, 10 Mio max), `title`, `doc_type` (brochure, reglement, faq, procedure), `institution_id`? → `201 {"id"}`, puis indexation en arrière-plan (`RAG_INDEX_ON_UPLOAD`) · 400 `INVALID_DOCUMENT` · 413 `DOCUMENT_TOO_LARGE` |
| GET | `/rag/documents?limit=20&offset=0&is_validated=false` | 🔒 `admin` | `[{"id","title","doc_type","institution_id","source_url","is_validated","http_status","created_at","last_fetched_at","last_changed_at","has_file","indexing"}]`, plus récents d'abord ; `indexing` `{state, chunks, searchable, indexed_at, error}`, `state` : `a_jour`, `en_cours`, `erreur` (message dans `error`), `jamais_indexe`, `modifie_depuis_indexation`, `autre_modele`, `source_inaccessible` ; `is_validated` facultatif (`false` = en attente de publication) |
| GET | `/rag/documents/{id}` | 🔒 `admin` | fiche · 404 `DOCUMENT_NOT_FOUND` |
| GET | `/rag/documents/{id}/file` | 🔒 `admin` | le PDF gardé sur le serveur (`has_file`), pour le vérifier avant de publier · 404 `DOCUMENT_NOT_FOUND` |
| POST | `/rag/documents/{id}/index` | 🔒 `admin` | (ré)indexe le PDF en arrière-plan → `202` fiche avec `indexing.state: en_cours` ; en cas d'échec, les anciens passages sont conservés · 404 · 409 `DOCUMENT_WITHOUT_FILE`, `INDEXING_IN_PROGRESS` |
| POST | `/rag/documents/{id}/publish` | 🔒 `admin` | publie le document : ses passages deviennent consultables par le chat (RAG) → fiche avec `is_validated: true` · 404 `DOCUMENT_NOT_FOUND` |
| POST | `/rag/documents/{id}/unpublish` | 🔒 `admin` | retire le document : le chat ne le consulte plus → fiche avec `is_validated: false` · 404 |
| GET | `/rag/status` | 🔒 `admin` | état de la base vectorielle (SA-94), lecture seule : `corpus`, `embedding_model` ; `chunks` `{total, searchable, other_model, orphan}` (`searchable` = consultables par le chat, mêmes règles que la recherche ; `other_model` = autre modèle d'embedding, à réindexer ; `orphan` = sans document) ; `documents` `{total, published, indexed, unreachable}` ; `last_indexed_at`, `last_document_change_at` ; `to_index` `{total, items: [{id, title, reason}]}` : documents publiés `jamais_indexe` ou `modifie_depuis_indexation` (50 au plus) |

### Notifications et suivi du candidat
| Méthode | Route | Accès | Description |
|---|---|---|---|
| GET | `/notifications` | 🔒 | 50 derniers messages de la personne connectée : `id`, `application_id`, `type`, `subject`, `body`, `scheduled_for`, `read_at` |
| POST | `/notifications/read` | 🔒 | marque tous ses messages comme lus → `204` |

Étapes, relances et emails : [`suivi-candidat.md`](suivi-candidat.md).

### Règles métier (SA-83)
Les responsables définissent les règles en base (`business_rules`), sans toucher au code. Détails et exemples :
[`regles-metier.md`](regles-metier.md).

| Méthode | Route | Accès | Description |
|---|---|---|---|
| GET | `/rules?kind=eligibility&institution=IIT&active_only=true` | 🔒 `admin`, `direction`, `academic_iit`, `academic_isb` | règles (filtres facultatifs) |
| GET | `/rules/proposals` | 🔒 idem* | règles d'éligibilité proposées d'après les conditions lues sur les sites (lecture seule) : `proposals` `[{program_code, program_name, source_url, source_text, field, operator, value, message, name, replaces_rule_id, current_value}]`, à enregistrer par POST ou PUT `/rules` ; `manual` : formations dont les conditions ne se traduisent pas en règle |
| POST | `/rules` | 🔒 idem* | `{"kind" (eligibility, discount, required_info), "name", "institution_code"?, "program_level"?, "program_code"?, "field", "operator"?, "value"?, "discount_percent"?, "fee_type"?, "question"?, "message"?, "priority"?, "is_active"?}` → `201 RuleOut` · 422 `INVALID_RULE` |
| PUT | `/rules/{id}` | 🔒 idem* | remplace la règle · 404 `RULE_NOT_FOUND` |
| DELETE | `/rules/{id}` | 🔒 idem* | → `204` |
| POST | `/orientation/evaluate` | 🌐 | `{"profile": {"bac_section","bac_average","math_grade","bac_year","current_level","interests","city","payment_mode" (full, installments)} (tout facultatif), "program_codes"?, "institution_code"?, "program_level"?}` → `{"questions": [{"field","question","priority"}], "programs": [{"code","status" (eligible, non_eligible, a_completer),"has_conditions" (false = aucune condition d'accès saisie : ne pas présenter comme accessible),"reasons","conditions" (messages des règles, même remplies),"missing_fields","fees": [{"amount","discount_percent","final_amount",…}],"possible_discounts"}], "disclaimer"}` · **pré-orientation indicative**, jamais une décision |

\* un responsable académique ne gère que les règles de son établissement (403 `OUT_OF_SCOPE`, y compris pour une règle générale).

### Banque de questions et critères de notation (SA-78)
Les questions sont liées à une formation. La banque est administrée par `admin`, `academic_iit` et
`academic_isb` ; chaque responsable académique est limité aux formations de son établissement.
Les réponses de référence ne sont exposées qu'à ces rôles de gestion.

| Méthode | Route | Accès | Description |
|---|---|---|---|
| GET | `/question-bank?program_code=IIT-ING-GI&dimension=connaissances&difficulty=moyenne&active_only=true` | 🔒 responsables académiques / `admin` | liste filtrable et paginée (50 par défaut, maximum 100) |
| POST | `/programs/{code}/question-bank` | 🔒 mêmes rôles | crée une question pour une formation, avec dimension, type, difficulté, options, réponse(s) de référence et critères de notation |
| GET | `/question-bank/{id}` | 🔒 mêmes rôles | détail de la question, réponses attendues et critères ; hors périmètre IIT/ISB retourne 404 |
| PUT | `/question-bank/{id}` | 🔒 mêmes rôles | remplace la question et ses données de correction |
| DELETE | `/question-bank/{id}` | 🔒 mêmes rôles | supprime la question, ses réponses de référence et critères associés |

### Entretiens interactifs et rapports de compétences (SA-79, SA-80)
| Méthode | Route | Accès | Description |
|---|---|---|---|
| POST | `/interviews/sessions` | 🔒 `candidate` | démarre ou reprend une session pour une formation (`program_code`, `num_questions`?, `application_reference`?) · `201` · avec `application_reference`, une session commencée sans dossier est rattachée à ce dossier, celle d'un autre dossier n'est jamais reprise ; au moins 5 questions, et 409 `APPLICATION_PROGRAM_MISMATCH` si la formation n'est pas celle du dossier |
| GET | `/interviews/sessions` | 🔒 propriétaire / enseignants / responsables | liste les sessions d'entretien (filtrable par `status`) |
| GET | `/interviews/sessions/{id}` | 🔒 propriétaire / enseignants / responsables | progression et question en cours (sans réponses de référence) |
| POST | `/interviews/sessions/{id}/answers` | 🔒 propriétaire | enregistre une réponse, renvoie une relance (`follow_up`), la question suivante (`next_question`) ou le bilan final (`completed`) |
| POST | `/interviews/sessions/{id}/abandon` | 🔒 propriétaire | abandonne une session en cours |
| GET | `/interviews/sessions/{id}/report` | 🔒 propriétaire / enseignants / responsables | rapport de compétences de la session |
| GET | `/interviews/reports` | 🔒 `admin`, `direction`, `academic_iit`, `academic_isb`, `interviewer` | rapports de compétences pour l'enseignant (filtres `program_code`, `has_unreliable`) |
| GET | `/interviews/reports/{id}` | 🔒 mêmes rôles | détail d'un rapport de compétences |

Dimensions : `connaissances`, `motivation`, `accompagnement`. Types : `choix_unique`, `choix_multiple`,
`ouverte`. Difficultés : `facile`, `moyenne`, `difficile`. Les choix exigent des options uniques et des réponses
de référence correspondantes ; une question à choix unique a exactement une réponse correcte. Une question
ouverte exige au moins un critère, et la somme de leurs points doit égaler le barème maximal.

### Agent (SA-67)
| Méthode | Route | Accès | Description |
|---|---|---|---|
| GET | `/agent/tools` | 🔒 `admin`, `direction`, `academic_iit`, `academic_isb` | outils de l'agent : `name`, `description`, `kind` (read, action), `roles` (`visitor` = sans compte), `enabled` (`AGENT_DISABLED_TOOLS`), `confirmation`, `parameters` (schéma JSON). Voir [`agent.md`](agent.md). |
| GET | `/agent/tool-calls?tool=&status=&limit=50` | 🔒 `admin`, `direction` | journal des appels d'outils (SA-63), plus récents d'abord : `role`, `tool`, `kind`, `arguments`, `status` (executed, refused, invalid, error, pending_confirmation, confirmed, cancelled, expired), `result` (résumé), `conversation_id`, `created_at` |

## Sprints suivants — routes réservées (ne pas réutiliser ces chemins)

| Route | Epic prévue |
|---|---|
| `POST /chat/audio` | Réponse lue à voix haute (TTS) |
| `GET/PUT /candidates/me/profile` | Profil candidat |
| `POST /orientation/recommendations`, `PATCH /recommendations/{id}` | Agent d'orientation + RAG, validation humaine |
| `POST /quizzes`, `POST /quizzes/{id}/answers` | QCM personnalisé |
| `POST /interviews/{id}/decision` | Entretien et décision |
| `GET /dashboard/stats` | Dashboard direction |
