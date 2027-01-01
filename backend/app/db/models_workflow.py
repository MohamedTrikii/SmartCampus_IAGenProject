"""Modèle relationnel des processus métier (SA-11, suite).

Couvre les processus définis par l'équipe :
  - Préinscription (dossier de candidature + orientation validée par un humain + consentement)
  - Demande d'équivalence
  - Pièces justificatives
  - QCM personnalisé
  - Disponibilités, rendez-vous et entretien
  - Notifications / relances (suivi agentique)
  - Profil candidat (construit par la conversation)
  - Historique des statuts (traçabilité + tunnel de conversion du dashboard direction)
"""
import enum
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models import Base, Program, User, utcnow


# ---------------------------------------------------------------- statuts
class ApplicationStatus(str, enum.Enum):
    """Cycle de vie unique du dossier de candidature (préinscription → inscription)."""

    brouillon = "brouillon"
    soumise = "soumise"
    en_traitement = "en_traitement"
    complement_demande = "complement_demande"
    en_attente_qcm = "en_attente_qcm"
    qcm_termine = "qcm_termine"
    prete_entretien = "prete_entretien"
    entretien_planifie = "entretien_planifie"
    acceptee = "acceptee"
    refusee = "refusee"
    inscrit = "inscrit"
    abandonnee = "abandonnee"


class EquivalenceStatus(str, enum.Enum):
    brouillon = "brouillon"
    soumise = "soumise"
    en_traitement = "en_traitement"
    complement_demande = "complement_demande"
    acceptee = "acceptee"
    refusee = "refusee"


class EquivalenceReportStatus(str, enum.Enum):
    a_examiner = "a_examiner"
    valide = "valide"
    refuse = "refuse"


class RecommendationStatus(str, enum.Enum):
    proposee = "proposee"  # générée par l'IA
    validee = "validee"  # confirmée par le responsable académique
    ajustee = "ajustee"  # modifiée par le responsable académique


class QuizStatus(str, enum.Enum):
    genere = "genere"
    en_cours = "en_cours"
    termine = "termine"
    expire = "expire"


class InterviewSessionStatus(str, enum.Enum):
    en_cours = "en_cours"
    termine = "termine"
    abandonne = "abandonne"


class QuestionDimension(str, enum.Enum):
    connaissances = "connaissances"
    motivation = "motivation"
    accompagnement = "accompagnement"


class QuestionType(str, enum.Enum):
    choix_unique = "choix_unique"
    choix_multiple = "choix_multiple"
    ouverte = "ouverte"


class QuestionDifficulty(str, enum.Enum):
    facile = "facile"
    moyenne = "moyenne"
    difficile = "difficile"


class AppointmentStatus(str, enum.Enum):
    en_attente = "en_attente"
    confirme = "confirme"
    reporte = "reporte"
    annule = "annule"
    termine = "termine"


class InterviewResult(str, enum.Enum):
    favorable = "favorable"
    defavorable = "defavorable"
    complement_demande = "complement_demande"
    transmis = "transmis"  # dossier transmis à l'étape suivante


class NotificationStatus(str, enum.Enum):
    a_envoyer = "a_envoyer"
    envoyee = "envoyee"
    echec = "echec"


class NotificationType(str, enum.Enum):
    confirmation = "confirmation"
    complement = "complement"
    decision = "decision"
    rappel_rdv = "rappel_rdv"
    relance = "relance"
    escalade = "escalade"


# ---------------------------------------------------------------- profil
class CandidateProfile(Base):
    """Profil construit progressivement par l'agent conversationnel, puis complété par le candidat."""

    __tablename__ = "candidate_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    birth_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    city: Mapped[str | None] = mapped_column(String(100))
    current_level: Mapped[str | None] = mapped_column(String(50))  # terminale, bac, licence...
    bac_section: Mapped[str | None] = mapped_column(String(100))
    bac_year: Mapped[int | None] = mapped_column(Integer)
    bac_average: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    favorite_subjects: Mapped[list[str]] = mapped_column(JSON, default=list)
    interests: Mapped[list[str]] = mapped_column(JSON, default=list)
    career_goal: Mapped[str | None] = mapped_column(Text)
    constraints: Mapped[str | None] = mapped_column(Text)  # budget, ville, rythme...
    preferred_language: Mapped[str | None] = mapped_column(String(10))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    user: Mapped[User] = relationship()


# ---------------------------------------------------------------- préinscription
class Application(Base):
    """Demande de préinscription = dossier de candidature."""

    __tablename__ = "applications"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    reference: Mapped[str] = mapped_column(String(20), unique=True, index=True)  # PRE-2026-000123
    candidate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    program_id: Mapped[int | None] = mapped_column(ForeignKey("programs.id"), index=True)  # choix du candidat
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("conversations.id", ondelete="SET NULL"))
    status: Mapped[ApplicationStatus] = mapped_column(
        Enum(ApplicationStatus, name="application_status"), default=ApplicationStatus.brouillon, index=True
    )
    # consentement RGPD / données personnelles (exigé par le sujet)
    consent_given_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consent_text_version: Mapped[str | None] = mapped_column(String(20))
    draft_consent_given_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    draft_consent_text_version: Mapped[str | None] = mapped_column(String(20))
    academic_data: Mapped[dict | None] = mapped_column(JSON)
    # suivi agentique
    last_candidate_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    reminder_count: Mapped[int] = mapped_column(Integer, default=0)
    assigned_advisor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))  # après escalade
    reviewer_comment: Mapped[str | None] = mapped_column(Text)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    candidate: Mapped[User] = relationship(foreign_keys=[candidate_id])
    program: Mapped[Program | None] = relationship()
    recommendations: Mapped[list["Recommendation"]] = relationship(
        back_populates="application", cascade="all, delete-orphan"
    )
    attachments: Mapped[list["Attachment"]] = relationship(back_populates="application")
    quizzes: Mapped[list["Quiz"]] = relationship(back_populates="application", cascade="all, delete-orphan")
    appointments: Mapped[list["Appointment"]] = relationship(back_populates="application")


class Recommendation(Base):
    """Formation recommandée par l'IA, avec justification, puis validée/ajustée par un humain."""

    __tablename__ = "recommendations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), index=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"))
    rank: Mapped[int] = mapped_column(Integer)  # 1 = meilleure correspondance
    compatibility_score: Mapped[int | None] = mapped_column(Integer)  # 0-100
    justification: Mapped[str] = mapped_column(Text)
    sources: Mapped[list[str]] = mapped_column(JSON, default=list)  # documents RAG cités
    status: Mapped[RecommendationStatus] = mapped_column(
        Enum(RecommendationStatus, name="recommendation_status"), default=RecommendationStatus.proposee
    )
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    review_comment: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    application: Mapped[Application] = relationship(back_populates="recommendations")
    program: Mapped[Program] = relationship()


# ---------------------------------------------------------------- équivalence
class EquivalenceRequest(Base):
    __tablename__ = "equivalence_requests"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    reference: Mapped[str] = mapped_column(String(20), unique=True, index=True)  # EQV-2026-000045
    candidate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    target_program_id: Mapped[int | None] = mapped_column(ForeignKey("programs.id"))
    previous_institution: Mapped[str] = mapped_column(String(200))
    previous_diploma: Mapped[str] = mapped_column(String(200))
    academic_path: Mapped[str | None] = mapped_column(Text)
    status: Mapped[EquivalenceStatus] = mapped_column(
        Enum(EquivalenceStatus, name="equivalence_status"), default=EquivalenceStatus.brouillon, index=True
    )
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    decision_comment: Mapped[str | None] = mapped_column(Text)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    candidate: Mapped[User] = relationship(foreign_keys=[candidate_id])
    target_program: Mapped[Program | None] = relationship()
    attachments: Mapped[list["Attachment"]] = relationship(back_populates="equivalence_request")
    courses: Mapped[list["EquivalenceCourse"]] = relationship(
        back_populates="equivalence_request", cascade="all, delete-orphan"
    )
    reports: Mapped[list["EquivalenceReport"]] = relationship(
        back_populates="equivalence_request",
        cascade="all, delete-orphan",
        order_by="EquivalenceReport.created_at.desc()",
    )


class EquivalenceCourse(Base):
    """Matière suivie, extraite d'un relevé puis vérifiable/corrigeable par le candidat."""

    __tablename__ = "equivalence_courses"
    __table_args__ = (
        CheckConstraint(
            "(grade IS NULL OR grade >= 0) AND "
            "(max_grade IS NULL OR max_grade > 0) AND "
            "(grade IS NULL OR max_grade IS NULL OR grade <= max_grade) AND "
            "(credits IS NULL OR credits > 0)",
            name="ck_equivalence_courses_grade_credits",
        ),
        CheckConstraint("hours IS NULL OR hours > 0", name="ck_equivalence_courses_hours"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    equivalence_request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("equivalence_requests.id", ondelete="CASCADE"), index=True
    )
    source_attachment_id: Mapped[int | None] = mapped_column(
        ForeignKey("attachments.id", ondelete="SET NULL"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    academic_year: Mapped[str | None] = mapped_column(String(9))
    semester: Mapped[str | None] = mapped_column(String(30))
    grade: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    max_grade: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    credits: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    hours: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    competencies: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    description: Mapped[str | None] = mapped_column(Text)
    extracted: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    equivalence_request: Mapped[EquivalenceRequest] = relationship(back_populates="courses")
    source_attachment: Mapped["Attachment | None"] = relationship()


class EquivalenceReport(Base):
    """Rapport de pré-analyse d'équivalence (SA-72) — préparé par l'IA, décidé par un humain."""

    __tablename__ = "equivalence_reports"
    __table_args__ = (
        CheckConstraint(
            "indicative_rate >= 0 AND indicative_rate <= 100",
            name="ck_equivalence_reports_indicative_rate",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    equivalence_request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("equivalence_requests.id", ondelete="CASCADE"), index=True
    )
    target_program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"), index=True)
    status: Mapped[EquivalenceReportStatus] = mapped_column(
        Enum(EquivalenceReportStatus, name="equivalence_report_status"),
        default=EquivalenceReportStatus.a_examiner,
        index=True,
    )
    indicative_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    course_matches: Mapped[list[dict]] = mapped_column(JSON, default=list)
    missing_courses: Mapped[list[dict]] = mapped_column(JSON, default=list)
    summary: Mapped[str] = mapped_column(Text)
    analysis_source: Mapped[str] = mapped_column(String(30), default="regles")
    generated_by_model: Mapped[str | None] = mapped_column(String(100))
    generated_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decision_comment: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    equivalence_request: Mapped[EquivalenceRequest] = relationship(back_populates="reports")
    target_program: Mapped[Program] = relationship()


# ---------------------------------------------------------------- pièces jointes
class Attachment(Base):
    """Pièce justificative rattachée à une préinscription OU à une demande d'équivalence."""

    __tablename__ = "attachments"
    __table_args__ = (
        CheckConstraint(
            "(application_id IS NOT NULL) <> (equivalence_request_id IS NOT NULL)",
            name="ck_attachment_single_owner",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    application_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), index=True
    )
    equivalence_request_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("equivalence_requests.id", ondelete="CASCADE"), index=True
    )
    doc_type: Mapped[str] = mapped_column(String(50))  # releve_notes, diplome, cin, photo...
    original_name: Mapped[str] = mapped_column(String(255))
    storage_path: Mapped[str] = mapped_column(String(500))
    mime_type: Mapped[str | None] = mapped_column(String(100))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    extracted_text: Mapped[str | None] = mapped_column(Text)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    application: Mapped[Application | None] = relationship(back_populates="attachments")
    equivalence_request: Mapped[EquivalenceRequest | None] = relationship(back_populates="attachments")


# ---------------------------------------------------------------- QCM
class Quiz(Base):
    __tablename__ = "quizzes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), index=True)
    status: Mapped[QuizStatus] = mapped_column(Enum(QuizStatus, name="quiz_status"), default=QuizStatus.genere)
    # [{"id","dimension":"connaissances|motivation|accompagnement","question","options":[...],"answer_index"}]
    questions: Mapped[list[dict]] = mapped_column(JSON, default=list)
    answers: Mapped[dict] = mapped_column(JSON, default=dict)  # {question_id: option_index}
    score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    max_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    summary_for_interviewer: Mapped[str | None] = mapped_column(Text)  # synthèse générée par l'IA
    generated_by_model: Mapped[str | None] = mapped_column(String(100))
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    application: Mapped[Application] = relationship(back_populates="quizzes")


class QuestionBankQuestion(Base):
    """Question réutilisable et barémée dans le contexte d'une formation."""

    __tablename__ = "question_bank_questions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id", ondelete="CASCADE"), index=True)
    dimension: Mapped[QuestionDimension] = mapped_column(
        Enum(QuestionDimension, name="question_dimension"), index=True
    )
    question_type: Mapped[QuestionType] = mapped_column(Enum(QuestionType, name="question_type"))
    difficulty: Mapped[QuestionDifficulty] = mapped_column(
        Enum(QuestionDifficulty, name="question_difficulty"), index=True
    )
    prompt: Mapped[str] = mapped_column(Text)
    options: Mapped[list[str]] = mapped_column(JSON, default=list)
    max_score: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    program: Mapped[Program] = relationship()
    reference_answers: Mapped[list["QuestionReferenceAnswer"]] = relationship(
        back_populates="question", cascade="all, delete-orphan", order_by="QuestionReferenceAnswer.position"
    )
    criteria: Mapped[list["QuestionEvaluationCriterion"]] = relationship(
        back_populates="question", cascade="all, delete-orphan", order_by="QuestionEvaluationCriterion.position"
    )


class QuestionReferenceAnswer(Base):
    """Réponse de référence (ou réponse acceptable) pour une question de la banque."""

    __tablename__ = "question_reference_answers"
    __table_args__ = (
        CheckConstraint("position >= 0", name="ck_question_reference_answers_position"),
        CheckConstraint("length(answer_text) > 0", name="ck_question_reference_answers_text"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    question_id: Mapped[int] = mapped_column(
        ForeignKey("question_bank_questions.id", ondelete="CASCADE"), index=True
    )
    answer_text: Mapped[str] = mapped_column(Text)
    is_correct: Mapped[bool] = mapped_column(Boolean, default=False)
    position: Mapped[int] = mapped_column(Integer, default=0)

    question: Mapped[QuestionBankQuestion] = relationship(back_populates="reference_answers")


class QuestionEvaluationCriterion(Base):
    """Critère de correction et nombre maximal de points attribués."""

    __tablename__ = "question_evaluation_criteria"
    __table_args__ = (
        CheckConstraint("max_points > 0", name="ck_question_evaluation_criteria_max_points"),
        CheckConstraint("position >= 0", name="ck_question_evaluation_criteria_position"),
        CheckConstraint("length(name) > 0", name="ck_question_evaluation_criteria_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    question_id: Mapped[int] = mapped_column(
        ForeignKey("question_bank_questions.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(150))
    description: Mapped[str] = mapped_column(Text)
    max_points: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    position: Mapped[int] = mapped_column(Integer, default=0)

    question: Mapped[QuestionBankQuestion] = relationship(back_populates="criteria")


class InterviewSession(Base):
    """Session d'entretien interactif mené dans le chat ou via l'API (SA-79)."""

    __tablename__ = "interview_sessions"
    __table_args__ = (CheckConstraint("current_index >= 0", name="ck_interview_sessions_current_index"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    candidate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"), index=True)
    application_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("applications.id", ondelete="SET NULL"), index=True
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL"), index=True
    )
    status: Mapped[InterviewSessionStatus] = mapped_column(
        Enum(InterviewSessionStatus, name="interview_session_status"),
        default=InterviewSessionStatus.en_cours,
        index=True,
    )
    current_index: Mapped[int] = mapped_column(Integer, default=0)
    questions: Mapped[list[dict]] = mapped_column(JSON, default=list)
    answers: Mapped[list[dict]] = mapped_column(JSON, default=list)
    generated_by_model: Mapped[str | None] = mapped_column(String(100))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    candidate: Mapped[User] = relationship()
    program: Mapped[Program] = relationship()
    application: Mapped[Application | None] = relationship()
    report: Mapped["CompetencyReport | None"] = relationship(
        back_populates="interview_session", uselist=False, cascade="all, delete-orphan"
    )


class CompetencyReport(Base):
    """Rapport de compétences généré pour l'enseignant après l'entretien (SA-80) — aucune décision par l'IA."""

    __tablename__ = "competency_reports"
    __table_args__ = (
        CheckConstraint("total_score >= 0 AND max_score >= 0", name="ck_competency_reports_scores"),
        CheckConstraint("percentage >= 0 AND percentage <= 100", name="ck_competency_reports_percentage"),
        CheckConstraint("unreliable_count >= 0", name="ck_competency_reports_unreliable_count"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    interview_session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("interview_sessions.id", ondelete="CASCADE"), unique=True, index=True
    )
    candidate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"), index=True)
    application_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("applications.id", ondelete="SET NULL"), index=True
    )
    total_score: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    max_score: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    percentage: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    level_assessment: Mapped[str] = mapped_column(String(50))
    question_evaluations: Mapped[list[dict]] = mapped_column(JSON, default=list)
    unreliable_count: Mapped[int] = mapped_column(Integer, default=0)
    strengths: Mapped[list[str]] = mapped_column(JSON, default=list)
    difficulties: Mapped[list[str]] = mapped_column(JSON, default=list)
    summary_for_teacher: Mapped[str] = mapped_column(Text)
    evaluation_source: Mapped[str] = mapped_column(String(30), default="grille")
    generated_by_model: Mapped[str | None] = mapped_column(String(100))
    disclaimer: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    interview_session: Mapped[InterviewSession] = relationship(back_populates="report")
    candidate: Mapped[User] = relationship()
    program: Mapped[Program] = relationship()


# ---------------------------------------------------------------- rendez-vous & entretien
class AvailabilitySlot(Base):
    """Créneau proposé par un responsable d'entretien."""

    __tablename__ = "availability_slots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    interviewer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    location: Mapped[str | None] = mapped_column(String(200))  # salle ou lien visio
    is_booked: Mapped[bool] = mapped_column(Boolean, default=False)


class Appointment(Base):
    __tablename__ = "appointments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applications.id"), index=True)
    slot_id: Mapped[int | None] = mapped_column(ForeignKey("availability_slots.id"))
    interviewer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    location: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[AppointmentStatus] = mapped_column(
        Enum(AppointmentStatus, name="appointment_status"), default=AppointmentStatus.en_attente, index=True
    )
    reschedule_count: Mapped[int] = mapped_column(Integer, default=0)
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    reminder_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    application: Mapped[Application] = relationship(back_populates="appointments")
    interview: Mapped["Interview | None"] = relationship(back_populates="appointment", uselist=False)


class Interview(Base):
    __tablename__ = "interviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    appointment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("appointments.id"), unique=True)
    interviewer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    knowledge_score: Mapped[int | None] = mapped_column(Integer)  # 0-20
    motivation_score: Mapped[int | None] = mapped_column(Integer)  # 0-20
    observations: Mapped[str | None] = mapped_column(Text)
    result: Mapped[InterviewResult | None] = mapped_column(Enum(InterviewResult, name="interview_result"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    appointment: Mapped[Appointment] = relationship(back_populates="interview")


# ---------------------------------------------------------------- notifications & traçabilité
class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    application_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("applications.id", ondelete="SET NULL"))
    type: Mapped[NotificationType] = mapped_column(Enum(NotificationType, name="notification_type"))
    channel: Mapped[str] = mapped_column(String(20), default="email")  # email | in_app
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    generated_by_ai: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[NotificationStatus] = mapped_column(
        Enum(NotificationStatus, name="notification_status"), default=NotificationStatus.a_envoyer
    )
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StatusHistory(Base):
    """Chaque changement de statut (dossier, équivalence, RDV) — audit et statistiques."""

    __tablename__ = "status_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(30), index=True)  # application | equivalence | appointment
    entity_id: Mapped[str] = mapped_column(String(36), index=True)
    old_status: Mapped[str | None] = mapped_column(String(30))
    new_status: Mapped[str] = mapped_column(String(30))
    changed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))  # None = système / agent IA
    actor_label: Mapped[str] = mapped_column(String(30), default="system")  # candidat, responsable, agent_ia...
    comment: Mapped[str | None] = mapped_column(Text)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
