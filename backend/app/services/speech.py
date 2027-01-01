"""Transcription des messages vocaux du chat, indépendante de la logique de conversation.

Le texte transcrit revient au candidat, qui le relit et le corrige avant de l'envoyer comme un message normal
(`input_mode = "audio"`). Rien n'est gardé : ni l'enregistrement, ni la transcription, ni dans les journaux.

Fournisseurs (STT_PROVIDER) :
  - none   : message vocal désactivé (défaut), l'interface n'affiche pas le micro ;
  - local  : Whisper dans le backend (requirements-audio.txt) ; la voix ne quitte pas le serveur. STT_MODEL reconnaît
             la langue et transcrit le français ; STT_MODEL_TN, entraîné sur le tunisien, prend le reste ;
  - openai : API compatible POST {STT_BASE_URL}/audio/transcriptions. Un service externe recevrait la voix des
             candidats : à décider par l'équipe, avec information des candidats.
Qualité mesurée : docs/message-vocal.md (llm-eval/voix_eval.py).
"""
import io
import logging
import os
import threading
from dataclasses import dataclass
from functools import lru_cache

import httpx

from app.core.config import settings

log = logging.getLogger("smartcampus.speech")

# type déclaré → format attendu au début du fichier (le type envoyé par le navigateur n'est pas une preuve)
AUDIO_TYPES = {
    "audio/webm": "webm", "video/webm": "webm", "audio/ogg": "ogg", "audio/wav": "wav", "audio/x-wav": "wav",
    "audio/wave": "wav", "audio/mpeg": "mp3", "audio/mp3": "mp3", "audio/mp4": "mp4", "video/mp4": "mp4",
    "audio/x-m4a": "mp4", "audio/m4a": "mp4",
}
PROVIDERS = ("local", "openai")
LANGUAGES = ("fr", "ar", "en")  # Whisper prend parfois le tunisien pour du persan ou de l'ourdou
DURATION_MARGIN_S = 5  # l'interface arrête à STT_MAX_SECONDS ; l'arrêt n'est pas exact à la seconde


class SpeechUnavailable(Exception):
    """Le moteur de transcription est absent ou n'a pas répondu correctement."""


class AudioUnreadable(Exception):
    """Le fichier a le bon en-tête mais son contenu audio est illisible."""


class AudioTooLong(Exception):
    """Enregistrement plus long que STT_MAX_SECONDS."""


@dataclass(frozen=True)
class Transcription:
    text: str
    language: str | None = None  # langue reconnue par le moteur (ex. "fr", "ar"), si disponible


def sniff_format(data: bytes) -> str | None:
    """Format réel d'après les premiers octets."""
    if data.startswith(b"\x1a\x45\xdf\xa3"):
        return "webm"
    if data.startswith(b"OggS"):
        return "ogg"
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "wav"
    if data.startswith(b"ID3") or (len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0):
        return "mp3"
    if data[4:8] == b"ftyp":
        return "mp4"
    return None


class LocalTranscriber:
    """Whisper dans le processus du backend (faster-whisper, CPU). Une transcription à la fois : chacune occupe
    déjà tous les cœurs du processeur, en lancer deux les ralentirait toutes les deux."""

    _lock = threading.Lock()

    def transcribe(self, data: bytes, filename: str, content_type: str) -> Transcription:
        with self._lock:
            model, decode_audio = load_model(settings.stt_model)
            try:
                audio = decode_audio(io.BytesIO(data), sampling_rate=16_000)
            except Exception as exc:  # PyAV lève des erreurs variées selon le fichier
                raise AudioUnreadable() from exc
            if len(audio) > (settings.stt_max_seconds + DURATION_MARGIN_S) * 16_000:
                raise AudioTooLong()
            try:
                # vad_filter : sans lui, Whisper invente une phrase quand l'enregistrement est silencieux
                options = {"vad_filter": True, "condition_on_previous_text": False}
                segments, info = model.transcribe(audio, **options)  # le texte n'est calculé qu'à la lecture
                scores = {info.language: 1.0} if info.language in LANGUAGES else dict(info.all_language_probs or [])
                language = max(LANGUAGES, key=lambda code: scores.get(code, 0))
                if language == "ar" and settings.stt_model_tn:
                    segments, _ = load_model(settings.stt_model_tn)[0].transcribe(audio, language="ar", **options)
                elif language != info.language:
                    segments, _ = model.transcribe(audio, language=language, **options)
                text = " ".join(segment.text.strip() for segment in segments).strip()
            except SpeechUnavailable:
                raise
            except Exception as exc:
                log.error("Transcription en échec (%s)", type(exc).__name__)  # jamais le son ni le texte
                raise SpeechUnavailable() from exc
        return Transcription(text, language if text else None)


@lru_cache(maxsize=2)
def load_model(name: str):
    """Charge Whisper une seule fois (téléchargé au premier usage dans le cache Hugging Face)."""
    # MKL réserve environ 2,7 Go par modèle sous Windows, contre 0,8 Go sans lui, pour la même vitesse
    os.environ.setdefault("CT2_USE_MKL", "0")
    try:
        from faster_whisper import WhisperModel
        from faster_whisper.audio import decode_audio

        return WhisperModel(name, device="cpu", compute_type="int8"), decode_audio
    except Exception as exc:  # paquet absent, modèle inconnu, téléchargement impossible
        log.error("Whisper indisponible (%s) : pip install -r requirements-audio.txt ?", type(exc).__name__)
        raise SpeechUnavailable() from exc


class ApiTranscriber:
    """API compatible OpenAI (Groq, serveur Whisper local…)."""

    def transcribe(self, data: bytes, filename: str, content_type: str) -> Transcription:
        try:
            response = httpx.post(
                f"{settings.stt_base_url.rstrip('/')}/audio/transcriptions",
                headers={"Authorization": f"Bearer {settings.stt_api_key}"},
                files={"file": (filename, data, content_type)},
                data={"model": settings.stt_model, "response_format": "json"},
                timeout=settings.stt_timeout_s,
            )
            response.raise_for_status()
            body = response.json()
            return Transcription(str(body["text"]).strip(), body.get("language"))
        except (httpx.HTTPError, KeyError, TypeError, ValueError, AttributeError) as exc:
            log.error("Transcription en échec (%s)", type(exc).__name__)
            raise SpeechUnavailable() from exc


def voice_enabled() -> bool:
    return settings.stt_provider in PROVIDERS


def get_transcriber() -> LocalTranscriber | ApiTranscriber:
    return ApiTranscriber() if settings.stt_provider == "openai" else LocalTranscriber()
