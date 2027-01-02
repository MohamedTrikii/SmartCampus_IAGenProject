from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    app_name: str = "SmartCampus AI"
    database_url: str = "postgresql+psycopg://smartcampus:smartcampus@localhost:5433/smartcampus"

    jwt_secret: str = "change-me-in-production"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60

    # compte administrateur créé par scripts/seed.py (valeurs de démo : à changer hors poste de dev)
    admin_email: str = "admin@smartcampus.local"
    admin_password: str = "Admin123!"
    # compte candidat de démonstration créé par scripts/demo.py (SA-100), même règle que le compte admin
    demo_candidate_email: str = "candidat.demo@smartcampus.local"
    demo_candidate_password: str = "Candidat123!"

    visitor_session_days: int = 7
    chat_history_window: int = 12  # nombre de messages renvoyés au LLM (mémoire courte)
    upload_dir: str = "uploads"
    # PDF officiels déposés par l'administration ou collectés par la synchronisation (SA-41, SA-42, SA-48)
    documents_dir: str = "documents"

    # LLM : "openai" = toute API compatible OpenAI (Ollama, vLLM, Groq...), "fake" = tests
    llm_provider: str = "openai"
    llm_base_url: str = "http://localhost:11434/v1"
    llm_api_key: str = "ollama"
    llm_model: str = "qwen2.5:7b-instruct"
    llm_temperature: float = 0.3
    llm_timeout_s: float = 120.0
    llm_max_tokens: int = 2000  # longueur maximale d'une réponse : un modèle qui boucle s'arrête
    chat_max_tokens: int = 600  # idem pour une réponse du chat
    # question en tunisien, en Arabizi ou en arabe : fr = réponse en français (les petits modèles écrivent mal le
    # dialecte, mesuré le 01/01/2027) ; same = réponse dans la langue du candidat, pour un modèle qui la maîtrise
    chat_dialect_reply: Literal["fr", "same"] = "fr"
    rag_embedding_model: str = "intfloat/multilingual-e5-base"
    rag_corpus: str = "iit"
    rag_top_k: int = 20
    rag_min_score: float = 0.65
    rag_max_sources: int = 5
    rag_max_other_schools: int = 3  # question sans école nommée : passages de l'ISB, de l'ISA et de 2I2S au plus
    # passages ignorés sous cette longueur (« INTRANET », titres seuls) : ils captaient les questions (SA-58)
    rag_min_chunk_chars: int = 100
    # PDF officiel déposé : indexé aussitôt en arrière-plan (SA-94) ; False = seulement à la demande
    rag_index_on_upload: bool = True
    # question en tunisien ou Arabizi reformulée en français avant la recherche (SA-58 : hit@5 33 % → 67-75 %)
    rag_query_rewrite: bool = True
    # tunisien et Arabizi : llm = reformulation par le modèle ; lexique = traduction mot à mot (app/llm/derja.py), sans
    # appel au LLM, et sens des mots donné au modèle du chat. À départager par l'essai Kaggle (docs/dialecte.md)
    dialect_mode: Literal["llm", "lexique"] = "lexique"
    # chat (SA-100) : extraits officiels cherchés avant l'appel du LLM, car un modèle de 3B n'appelle presque jamais
    # l'outil search_documents de lui-même ; RAG_PRESEARCH=false = l'agent ne consulte les documents que par l'outil
    rag_presearch: bool = True
    # question d'information : réponse directe avec ces extraits, sans outils (app/services/direct_answer.py)
    chat_direct_answers: bool = True
    rag_answer_passages: int = 8
    rag_answer_chars: int = 10000  # texte officiel donné au modèle, en tout
    rag_tool_excerpt_chars: int = 700  # longueur d'un extrait renvoyé à l'agent
    rag_prompt_max_tokens: int = 6000
    rag_history_turns: int = 4
    rag_llm_temperature: float = 0.1

    # Agent (docs/agent.md) : nombre maximal de tours d'outils avant une réponse obligatoire (latence bornée)
    agent_enabled: bool = True  # False = chat du Sprint 1 (aucun outil)
    agent_max_steps: int = 3
    # Jev (app/services/jev.py) : réponse à une demande de conseiller, modifiable par JEV_HUMAN_REPLY.
    # TODO : ajouter le contact officiel de l'établissement (à obtenir ; jamais une adresse personnelle).
    jev_human_reply: str = (
        "Je ne peux pas vous mettre en relation directe avec un conseiller depuis ce chat. Si votre dossier de "
        "préinscription est prêt pour l'entretien, vous pouvez réserver un créneau dans la rubrique « Rendez-vous » "
        "avec votre compte candidat. Pour toute autre demande, contactez directement votre établissement."
    )
    jev_timeout_s: float = 2.0
    # outils coupés sans toucher au code, ex. AGENT_DISABLED_TOOLS=["list_institutions"] (registre : app/agent/)
    agent_disabled_tools: list[str] = []

    # Limitation de débit, par minute (0 = désactivée) ; compteur en mémoire, par processus (app/core/rate_limit.py)
    rate_limit_chat_per_minute: int = 20
    rate_limit_login_per_minute: int = 10  # essais de mot de passe échoués, par adresse et par email

    # Message vocal (app/services/speech.py) : none = désactivé ; local = Whisper dans le backend
    # (requirements-audio.txt) ; openai = API compatible, qui reçoit alors la voix des candidats
    stt_provider: str = "none"
    stt_model: str = "small"
    stt_model_tn: str = "TheBiggyBang/whisper-small-tunisian-derja-ct2"  # local seulement ; vide = STT_MODEL partout
    stt_base_url: str = "http://localhost:8001/v1"  # openai seulement
    stt_api_key: str = "local"
    stt_timeout_s: float = 60.0
    stt_max_seconds: int = 60
    stt_max_bytes: int = 5 * 1024 * 1024

    cors_origins: list[str] = ["http://localhost:3000"]

    # Connexion avec Google / Microsoft / Facebook / LinkedIn (SA-82). Un fournisseur n'apparaît que si son
    # identifiant ET son secret sont renseignés. URL de retour à déclarer chez le fournisseur :
    #   {PUBLIC_API_URL}/api/v1/auth/oauth/<fournisseur>/callback
    public_api_url: str = "http://localhost:8000"
    frontend_url: str = "http://localhost:3000"
    oauth_google_client_id: str = ""
    oauth_google_client_secret: str = ""
    oauth_microsoft_client_id: str = ""
    oauth_microsoft_client_secret: str = ""
    oauth_microsoft_tenant: str = "common"  # common = comptes personnels et professionnels
    oauth_facebook_client_id: str = ""
    oauth_facebook_client_secret: str = ""
    oauth_linkedin_client_id: str = ""
    oauth_linkedin_client_secret: str = ""

    # Emails de suivi (app/services/mailer.py) : SMTP_HOST vide = aucun envoi, messages visibles dans « Mon espace »
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_security: Literal["starttls", "ssl", "none"] = "starttls"  # none : serveur de test local seulement
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""  # ex. SmartCampus <no-reply@exemple.tn> ; vide = SMTP_USER

    # Synchronisation automatique du catalogue depuis les sites officiels
    sync_sites: str = "IIT,ISB,ISA,2I2S,NAU"
    sync_interval_hours: int = 24
    sync_use_llm: bool = False  # le LLM complète les champs vides, chaque valeur est vérifiée dans la page
    sync_request_delay_s: float = 1.0


settings = Settings()
