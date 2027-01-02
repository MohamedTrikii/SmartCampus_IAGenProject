# Modèle de données — diagramme de classes (SA-11, SA-15)

24 tables PostgreSQL 16 (+ extension `pgvector` activée pour le RAG du sprint 2).
Code : `backend/app/db/models.py` (socle) et `backend/app/db/models_workflow.py` (workflows métier).

Migrations Alembic (`backend/alembic/versions/`) :

| Révision | Contenu |
|---|---|
| `0001` | socle : utilisateurs, sessions visiteurs, établissements, formations, conditions, frais, conversations, messages, documents officiels ; active `vector` si disponible |
| `0002` | workflows métier : profils, préinscriptions, recommandations, équivalences, pièces, QCM, créneaux, RDV, entretiens, notifications, historique des statuts |
| `0003` | synchronisation automatique : `catalog_sync_runs`, empreintes et dates des pages, `data_source`, durée nullable |
| `0004` | règles métier configurables |
| `0005` | comptes de connexion externes |
| `0006` | banque de questions et critères de notation par formation |
| `0007` | journal des actions de l'agent |
| `0008` | passages RAG et embeddings (`rag_chunks`, pgvector) |
| `0009` | matières d'équivalence et texte extrait des pièces |
| `0010` | matières officielles des programmes (`program_courses`) et rapports de pré-analyse d'équivalence (`equivalence_reports`) |
| `0011` | sessions d'entretien interactif (`interview_sessions`) et rapports de compétences (`competency_reports`) |
| `0012` | suivi de l'indexation des documents officiels |
| `0013` | brouillon de préinscription : consentement à la sauvegarde et informations académiques du dossier |
| `0014` | adresse email vérifiée et version des jetons (`users`) |
| `0015` | avis du candidat sur une réponse du chat (`messages.feedback`, `feedback_at`) |

Conventions : clés UUID pour les entités exposées à l'API (utilisateurs, sessions, conversations, messages,
dossiers), entiers pour les référentiels ; dates `timestamp with time zone` (UTC) ; **toutes les contraintes
uniques sont nommées** (`uq_<table>_<colonne>`) pour que les downgrades puissent les supprimer ; les
downgrades suppriment aussi les types enum PostgreSQL.

## 1. Socle (Sprint 1)

```mermaid
classDiagram
    direction LR

    class User {
      UUID id
      email (unique)
      password_hash (nullable : connexion sociale)
      full_name
      role : UserRole
      is_active
      email_verified_at (nullable)
      token_version
      created_at
    }
    class UserRole {
      <<enumeration>>
      candidate
      academic_iit
      academic_isb
      interviewer
      direction
      admin
    }
    class UserIdentity {
      int id
      provider (google, microsoft, facebook, linkedin)
      subject
      email
      last_login_at
    }
    User "1" *-- "*" UserIdentity : comptes externes (SA-82)
    class VisitorSession {
      UUID id
      user_id (nullable)
      preferred_language
      user_agent
      created_at
      last_seen_at
      expires_at
    }
    class Institution {
      code : IIT|ISB|ISA|2I2S|NAU
      name
      city
      website
    }
    class Program {
      code (unique)
      level : ProgramLevel
      name
      specialization
      duration_years (nullable)
      language
      career_outcomes : JSON
      bridges : JSON
      is_active
      source_url
      data_source : manual|scraped
      page_hash
      last_synced_at
    }
    class ProgramLevel {
      <<enumeration>>
      licence
      prepa
      ingenieur
      master
      autre
    }
    class AdmissionRequirement {
      bac_sections : JSON
      min_average
      required_diploma
      notes
    }
    class ProgramFee {
      academic_year
      fee_type
      amount
      currency
      is_official
    }
    class Conversation {
      UUID id
      title
      detected_language
      memory : JSON
    }
    class Message {
      UUID id
      role : user|assistant|system
      content
      language
      input_mode : text|audio
      latency_ms
      model
      feedback : up|down
      feedback_at
    }
    class OfficialDocument {
      title
      doc_type
      source_url (unique)
      content_text
      content_hash
      http_status
      is_validated
      last_fetched_at
      last_changed_at
      indexing_started_at
      index_error
    }
    class CatalogSyncRun {
      trigger : cli|schedule|api
      dry_run
      status : running|success|partial|failed
      started_at
      finished_at
      stats : JSON
      changes : JSON
      errors : JSON
    }

    User .. UserRole
    Program .. ProgramLevel
    User "0..1" -- "*" VisitorSession : rattachée après inscription
    VisitorSession "1" *-- "*" Conversation
    Conversation "1" *-- "*" Message
    Institution "1" -- "*" Program
    Institution "0..1" -- "*" OfficialDocument
    Program "1" *-- "*" AdmissionRequirement
    Program "1" *-- "*" ProgramFee : unique (programme, année, type)
```

## 2. Workflows métier (cf. `docs/acteurs-processus.md`)

```mermaid
classDiagram
    direction LR

    class User
    class Program
    class Conversation
    class CandidateProfile {
      bac_section
      bac_average
      favorite_subjects : JSON
      interests : JSON
      career_goal
      constraints
    }
    class Application {
      UUID id
      reference : PRE-AAAA-xxxxxx
      status : ApplicationStatus
      consent_given_at
      draft_consent_given_at
      academic_data : JSON
      submitted_at
      last_candidate_activity_at
      reminder_count
      assigned_advisor_id
    }
    class Recommendation {
      rank
      compatibility_score
      justification
      sources : JSON
      status : proposee|validee|ajustee
      reviewed_by_id
    }
    class EquivalenceRequest {
      reference : EQV-AAAA-xxxxxx
      previous_institution
      previous_diploma
      status : EquivalenceStatus
      decided_at
    }
    class EquivalenceCourse {
      name
      academic_year
      semester
      grade
      max_grade
      credits
      description
      extracted
    }
    class Attachment {
      doc_type
      storage_path
      is_verified
      extracted_text
    }
    class Quiz {
      questions : JSON
      answers : JSON
      score
      summary_for_interviewer
      status
      deadline_at
    }
    class QuestionBankQuestion {
      dimension : QuestionDimension
      question_type : QuestionType
      difficulty : QuestionDifficulty
      prompt
      options : JSON
      max_score
      is_active
    }
    class QuestionReferenceAnswer {
      answer_text
      is_correct
      position
    }
    class QuestionEvaluationCriterion {
      name
      description
      max_points
      position
    }
    class AvailabilitySlot {
      starts_at
      ends_at
      is_booked
    }
    class Appointment {
      starts_at
      status : AppointmentStatus
      reschedule_count (max 2)
    }
    class Interview {
      knowledge_score
      motivation_score
      observations
      result : InterviewResult
    }
    class Notification {
      type
      channel
      subject
      generated_by_ai
      status
    }
    class StatusHistory {
      entity_type
      entity_id
      old_status
      new_status
      actor_label
      comment
    }

    User "1" -- "0..1" CandidateProfile
    User "1" -- "*" Application : candidat
    Application "*" -- "0..1" Program : formation choisie
    Application "*" -- "0..1" Conversation : origine
    Application "1" *-- "*" Recommendation
    Recommendation "*" -- "1" Program
    User "1" -- "*" EquivalenceRequest
    Application "1" *-- "*" Attachment
    EquivalenceRequest "1" *-- "*" Attachment
    EquivalenceRequest "1" *-- "*" EquivalenceCourse
    EquivalenceCourse "*" --> "0..1" Attachment : pièce source
    Application "1" *-- "*" Quiz
    Program "1" *-- "*" QuestionBankQuestion
    QuestionBankQuestion "1" *-- "*" QuestionReferenceAnswer
    QuestionBankQuestion "1" *-- "*" QuestionEvaluationCriterion
    User "1" -- "*" AvailabilitySlot : resp. entretien
    Application "1" -- "*" Appointment
    Appointment "*" -- "0..1" AvailabilitySlot
    Appointment "1" -- "0..1" Interview
    User "1" -- "*" Notification
    Application "1" -- "*" StatusHistory : historique
```

Règles d'intégrité notables :

- une pièce jointe appartient **soit** à une préinscription **soit** à une équivalence (`ck_attachment_single_owner`) ;
- un relevé d'équivalence conserve le texte PDF extrait ; les matières associées restent modifiables par le candidat ;
- une demande d'équivalence ne peut être soumise sans un relevé de notes et au moins une matière (`workflow.py`) ;
- les notes sont positives ou nulles, ne dépassent pas la note maximale et les crédits sont strictement positifs ;
- un seul tarif par (formation, année universitaire, type de frais) (`uq_program_fees_program_year_type`) ;
- `programs.duration_years` est **nullable** : une durée non écrite sur le site officiel n'est jamais inventée ;
- les statuts ne changent que via `app/domain/workflow.py::change_status()`, qui écrit dans `status_history`.
- un compte externe est unique par (fournisseur, identifiant) (`uq_user_identities_provider_subject`) ;
- une remise est comprise entre 0 (exclu) et 100 % (`discount_percent_range`).

## Règles métier (SA-83)

```mermaid
classDiagram
    class BusinessRule {
      +int id
      +RuleKind kind
      +str name
      +ProgramLevel? program_level
      +str field
      +str? operator
      +json? value
      +decimal? discount_percent
      +str? fee_type
      +str? question
      +str? message
      +int priority
      +bool is_active
    }
    Institution "0..1" -- "*" BusinessRule : portée
    Program "0..1" -- "*" BusinessRule : portée
    User "0..1" -- "*" BusinessRule : créée par
```

`RuleKind` : `eligibility`, `discount`, `required_info`. Détails : [`regles-metier.md`](regles-metier.md).

## Journal de l'agent (SA-63)

```mermaid
classDiagram
    class AgentToolCall {
      +int id
      +str role
      +str tool
      +str? kind
      +json arguments
      +str status
      +str? result
      +datetime created_at
    }
    Conversation "0..1" -- "*" AgentToolCall : appels d'outils
    User "0..1" -- "*" AgentToolCall : utilisateur connecté
```

`status` : `executed`, `refused`, `invalid`, `error`, `pending_confirmation`, `confirmed`, `cancelled`, `expired`.
Détails : [`agent.md`](agent.md) § 6 bis.
