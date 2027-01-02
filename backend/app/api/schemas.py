import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, computed_field

from app.core.config import settings
from app.db.models import MessageRole, ProgramLevel, UserRole


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- sessions / auth ---
class SessionOut(ORM):
    session_id: uuid.UUID = Field(validation_alias="id")
    expires_at: datetime
    user_id: uuid.UUID | None = None


class RegisterIn(BaseModel):
    email: EmailStr
    # bcrypt ne prend en compte que 72 octets : au-delà, deux mots de passe différents seraient acceptés
    password: str = Field(min_length=8, max_length=72)
    full_name: str = Field(min_length=2, max_length=150)


class UserOut(ORM):
    id: uuid.UUID
    # adresse déjà validée à l'inscription : pas de nouvelle validation en sortie, sinon le compte de démo
    # admin@smartcampus.local (domaine réservé « .local ») ne peut plus lire son profil (erreur 500)
    email: str
    full_name: str
    role: UserRole
    created_at: datetime
    email_verified_at: datetime | None = Field(default=None, exclude=True)

    @computed_field
    @property
    def email_to_confirm(self) -> bool:
        """Vrai si l'envoi d'emails est activé et que l'adresse n'est pas encore confirmée (SA-84)."""
        return bool(settings.smtp_host) and self.email_verified_at is None


class ForgotPasswordIn(BaseModel):
    email: EmailStr


class ResetPasswordIn(BaseModel):
    token: str = Field(max_length=2000)
    password: str = Field(min_length=8, max_length=72)


class EmailTokenIn(BaseModel):
    token: str = Field(max_length=2000)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class RoleUpdateIn(BaseModel):
    role: UserRole


# --- catalogue ---
class InstitutionOut(ORM):
    id: int
    code: str
    name: str
    city: str | None


class RequirementIO(ORM):
    bac_sections: list[str] = []
    min_average: Decimal | None = None
    required_diploma: str | None = None
    notes: str | None = None


class FeeIO(ORM):
    academic_year: str
    fee_type: str
    amount: Decimal
    currency: str = "TND"
    is_official: bool = False


class ProgramBase(BaseModel):
    level: ProgramLevel
    name: str
    specialization: str | None = None
    duration_years: int | None = Field(default=None, ge=1, le=8)
    language: str | None = None
    description: str | None = None
    career_outcomes: list[str] = []
    bridges: list[str] = []
    source_url: str | None = None
    requirements: list[RequirementIO] = []
    fees: list[FeeIO] = []


class ProgramIn(ProgramBase):
    code: str = Field(min_length=2, max_length=40)
    institution_code: str


class ProgramOut(ProgramBase, ORM):
    code: str
    institution: InstitutionOut
    data_source: str
    last_synced_at: datetime | None
    updated_at: datetime


class ProgramSummary(ORM):
    code: str
    name: str
    level: ProgramLevel
    duration_years: int | None
    institution: InstitutionOut


# --- chat ---
class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: uuid.UUID | None = None
    input_mode: Literal["text", "audio"] = "text"  # audio = texte transcrit, relu par le candidat


class ChatSourceOut(BaseModel):
    """Passage d'un document officiel cité dans la réponse du chat (numéro [n] du texte)."""

    ref: int
    document_id: str
    titre: str
    version: str | None = None
    page: int | None = None
    section: str | None = None
    url: str | None = None  # page ou PDF du site officiel ; absent pour un PDF déposé par l'administration


class ChatPendingActionOut(BaseModel):
    name: str  # outil, ex. create_application_draft
    expires_at: datetime  # au-delà, le backend ne l'exécute plus (PENDING_MINUTES)


class ChatOut(BaseModel):
    conversation_id: uuid.UUID
    message_id: uuid.UUID  # réponse enregistrée : permet de donner un avis (SA-58)
    reply: str
    language: str
    # présent seulement si la réponse cite des documents officiels (SA-100) : contrat inchangé sinon
    sources: list[ChatSourceOut] | None = None
    # connexion progressive (SA-84) : démarche qui demande un compte (preinscription, rendez_vous, entretien,
    # suivi), présente seulement pour un visiteur sans compte qui veut la commencer : contrat inchangé sinon
    login_required: str | None = None
    # action proposée par l'agent, en attente de la confirmation du candidat (SA-63, boutons SA-83) : la réponse
    # est la question de confirmation ; présente seulement dans ce cas, contrat inchangé sinon
    pending_action: ChatPendingActionOut | None = None


class RagAskIn(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    conversation_id: uuid.UUID | None = None
    # facultatif : le candidat est identifié par son token ; s'il est fourni, il doit lui correspondre
    candidate_id: uuid.UUID | None = None


class RagSourceOut(BaseModel):
    document_id: str
    titre: str
    version: str | None = None
    page: int | None = None
    chunk_id: str
    score: float


class RagAskOut(BaseModel):
    conversation_id: uuid.UUID
    answer: str
    sources: list[RagSourceOut]
    has_reliable_answer: bool


class ConversationOut(ORM):
    id: uuid.UUID
    title: str | None
    detected_language: str | None
    created_at: datetime
    updated_at: datetime


class MessageOut(ORM):
    id: uuid.UUID
    role: MessageRole
    content: str
    language: str | None
    created_at: datetime
    feedback: str | None = None  # avis du candidat : up | down


class DocumentIndexingOut(ORM):
    # a_jour | en_cours | erreur | jamais_indexe | modifie_depuis_indexation | autre_modele | source_inaccessible
    state: str
    chunks: int
    searchable: int  # consultables par le chat
    indexed_at: datetime | None
    error: str | None  # message de la dernière indexation si elle a échoué


class OfficialDocumentOut(ORM):
    id: int
    title: str
    doc_type: str
    institution_id: int | None
    source_url: str | None
    is_validated: bool
    # suivi (SA-93, SA-94)
    http_status: int | None  # réponse du site à la dernière synchronisation
    created_at: datetime
    last_fetched_at: datetime | None
    last_changed_at: datetime | None
    has_file: bool = False  # PDF gardé sur le serveur : GET /rag/documents/{id}/file
    indexing: DocumentIndexingOut | None = None


class RagChunksStatusOut(BaseModel):
    total: int
    searchable: int  # consultables par le chat (mêmes règles que la recherche)
    other_model: int  # calculés avec un autre modèle d'embedding : à réindexer
    orphan: int  # sans document officiel correspondant


class RagDocumentsStatusOut(BaseModel):
    total: int
    published: int
    indexed: int
    unreachable: int  # dernière récupération en erreur HTTP


class RagDocumentToIndexOut(BaseModel):
    id: int
    title: str
    reason: str  # jamais_indexe | modifie_depuis_indexation


class RagToIndexOut(BaseModel):
    total: int
    items: list[RagDocumentToIndexOut]


class RagStatusOut(BaseModel):
    corpus: str
    embedding_model: str
    chunks: RagChunksStatusOut
    documents: RagDocumentsStatusOut
    last_indexed_at: datetime | None
    last_document_change_at: datetime | None
    to_index: RagToIndexOut
