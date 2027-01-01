"""Message vocal du chat : transcription seulement, le candidat relit avant d'envoyer.

Le texte revient dans le champ de saisie ; il est ensuite envoyé par `POST /chat/messages` avec
`input_mode = "audio"`. Une erreur de transcription ne déclenche donc jamais une action à la place du candidat.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, File, UploadFile, status
from pydantic import BaseModel

from app.api.deps import DbDep
from app.api.routes_chat import IdentityDep
from app.core.config import settings
from app.core.errors import ApiError
from app.core.rate_limit import chat_rate_limit
from app.llm.language import detect_language
from app.services.speech import (
    AUDIO_TYPES,
    ApiTranscriber,
    AudioTooLong,
    AudioUnreadable,
    LocalTranscriber,
    SpeechUnavailable,
    get_transcriber,
    sniff_format,
    voice_enabled,
)

router = APIRouter(prefix="/chat/audio", tags=["chat"])


class VoiceStatusOut(BaseModel):
    enabled: bool
    max_seconds: int


class TranscriptionOut(BaseModel):
    text: str
    language: str  # fr | ar | tn | arabizi, comme pour un message écrit


def _too_long() -> ApiError:
    return ApiError(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    f"Enregistrement trop long : {settings.stt_max_seconds} secondes au plus.", "AUDIO_TOO_LONG")


def _bad_format() -> ApiError:
    return ApiError(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Enregistrement illisible ou format non pris en charge.",
                    "AUDIO_FORMAT")


@router.get("", response_model=VoiceStatusOut, summary="Le message vocal est-il activé ?")
def voice_status():
    return VoiceStatusOut(enabled=voice_enabled(), max_seconds=settings.stt_max_seconds)


# `def` et non `async def` : la transcription dure plusieurs secondes et bloquerait toutes les autres requêtes
@router.post("/transcribe", response_model=TranscriptionOut, dependencies=[Depends(chat_rate_limit)],
             summary="Transcrire un message vocal (relu par le candidat avant l'envoi)")
def transcribe(
    db: DbDep,
    _identity: IdentityDep,
    transcriber: Annotated[LocalTranscriber | ApiTranscriber, Depends(get_transcriber)],
    file: Annotated[UploadFile, File(description="Enregistrement webm, ogg, wav, mp3 ou m4a")],
):
    if not voice_enabled():
        raise ApiError(status.HTTP_503_SERVICE_UNAVAILABLE, "Le message vocal n'est pas activé sur ce serveur.",
                       "VOICE_DISABLED")
    content_type = (file.content_type or "").split(";")[0].strip().lower()
    expected = AUDIO_TYPES.get(content_type)
    if expected is None:
        raise _bad_format()
    data = file.file.read(settings.stt_max_bytes + 1)
    if len(data) > settings.stt_max_bytes:
        raise _too_long()
    if sniff_format(data) != expected:
        raise _bad_format()
    db.commit()  # session visiteur à jour, et connexion à la base rendue pendant la transcription
    try:
        result = transcriber.transcribe(data, f"message.{expected}", content_type)
    except AudioTooLong as exc:
        raise _too_long() from exc
    except AudioUnreadable as exc:
        raise _bad_format() from exc
    except SpeechUnavailable as exc:
        raise ApiError(status.HTTP_503_SERVICE_UNAVAILABLE,
                       "Transcription indisponible : réessayez ou écrivez votre message.", "STT_UNAVAILABLE") from exc
    if not result.text:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_ENTITY, "Aucune parole entendue : réessayez plus près du micro.",
                       "NO_SPEECH")
    return TranscriptionOut(text=result.text[:4000], language=detect_language(result.text))
