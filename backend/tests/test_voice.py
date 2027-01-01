"""Message vocal : transcription (moteur simulé), contrôles du fichier, erreurs et origine du message."""
import io
import wave
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.db.models import Message, MessageRole
from app.main import app
from app.services import speech
from app.services.speech import (
    ApiTranscriber, AudioTooLong, AudioUnreadable, LocalTranscriber, SpeechUnavailable, Transcription, get_transcriber,
    sniff_format,
)
from conftest import TestingSession

API = "/api/v1/chat/audio"
WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 64
WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 32


class FakeTranscriber:
    def __init__(self):
        self.text, self.error, self.calls = "nheb na9ra informatique", None, []

    def transcribe(self, data, filename, content_type):
        self.calls.append((len(data), filename, content_type))
        if self.error:
            raise self.error
        return Transcription(self.text, "ar")


@pytest.fixture()
def voice(monkeypatch):
    monkeypatch.setattr(settings, "stt_provider", "local")
    fake = FakeTranscriber()
    app.dependency_overrides[get_transcriber] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_transcriber, None)


def post(client, session_id, data=WEBM, content_type="audio/webm;codecs=opus"):
    return client.post(f"{API}/transcribe", files={"file": ("message.webm", data, content_type)},
                       headers={"X-Session-Id": session_id})


def test_disabled_unless_configured(client, session_id, monkeypatch):
    monkeypatch.setattr(settings, "stt_provider", "none")  # quel que soit le .env du poste
    assert client.get(API).json()["enabled"] is False
    r = post(client, session_id)
    assert r.status_code == 503 and r.json()["code"] == "VOICE_DISABLED"


def test_transcription_is_returned_and_nothing_is_sent_to_the_chat(client, session_id, voice):
    assert client.get(API).json() == {"enabled": True, "max_seconds": 60}
    r = post(client, session_id)
    assert r.status_code == 200, r.text
    assert r.json() == {"text": "nheb na9ra informatique", "language": "arabizi"}
    assert voice.calls == [(len(WEBM), "message.webm", "audio/webm")]
    assert client.get("/api/v1/chat/conversations", headers={"X-Session-Id": session_id}).json() == []


def test_the_message_remembers_that_it_was_spoken(client, session_id):
    headers = {"X-Session-Id": session_id}
    for body in ({"message": "Bonjour", "input_mode": "audio"}, {"message": "Merci"}):
        assert client.post("/api/v1/chat/messages", json=body, headers=headers).status_code == 200
    assert client.post("/api/v1/chat/messages", json={"message": "x", "input_mode": "fax"},
                       headers=headers).status_code == 422
    with TestingSession() as db:
        modes = dict(db.execute(select(Message.content, Message.input_mode).where(Message.role == MessageRole.user)).all())
    assert modes == {"Bonjour": "audio", "Merci": "text"}


def test_identity_is_required(client, voice):
    r = client.post(f"{API}/transcribe", files={"file": ("a.webm", WEBM, "audio/webm")})
    assert r.status_code == 400 and r.json()["code"] == "SESSION_ID_MISSING"


def test_rate_limit_is_shared_with_the_chat(client, session_id, voice, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_chat_per_minute", 1)
    assert post(client, session_id).status_code == 200
    assert post(client, session_id).json()["code"] == "RATE_LIMITED"


def test_declared_type_must_match_the_file_content(client, session_id, voice):
    assert post(client, session_id, content_type="application/pdf").json()["code"] == "AUDIO_FORMAT"
    spoofed = post(client, session_id, data=b"%PDF-1.7 ...")
    assert spoofed.status_code == 415 and voice.calls == []
    assert post(client, session_id, data=b"").status_code == 415
    assert post(client, session_id, data=WAV, content_type="audio/wav").status_code == 200


def test_size_limit(client, session_id, voice, monkeypatch):
    monkeypatch.setattr(settings, "stt_max_bytes", 32)
    r = post(client, session_id)
    assert r.status_code == 413 and r.json()["code"] == "AUDIO_TOO_LONG" and voice.calls == []


@pytest.mark.parametrize(("error", "code"), [
    (SpeechUnavailable(), "STT_UNAVAILABLE"), (AudioUnreadable(), "AUDIO_FORMAT"), (AudioTooLong(), "AUDIO_TOO_LONG"),
])
def test_engine_errors(client, session_id, voice, error, code):
    voice.error = error
    assert post(client, session_id).json()["code"] == code


def test_silence(client, session_id, voice):
    voice.text = ""
    r = post(client, session_id)
    assert r.status_code == 422 and r.json()["code"] == "NO_SPEECH"


def test_sniff_format():
    assert sniff_format(WEBM) == "webm" and sniff_format(WAV) == "wav"
    assert sniff_format(b"OggS\x00") == "ogg" and sniff_format(b"ID3\x04") == "mp3"
    assert sniff_format(b"\x00\x00\x00\x20ftypM4A ") == "mp4" and sniff_format(b"hello") is None


def test_local_engine_joins_segments_and_bounds_the_duration(monkeypatch):
    options = {}

    class Model:
        def transcribe(self, audio, **kw):
            options.update(kw)
            return iter([SimpleNamespace(text=" Bonjour,"), SimpleNamespace(text=" merci.")]), SimpleNamespace(language="fr")

    def decode(stream, sampling_rate):
        data = stream.read()
        if data == b"casse":
            raise ValueError("illisible")
        return [0.0] * (len(data) * sampling_rate)  # un octet = une seconde

    monkeypatch.setattr(speech, "load_model", lambda _name: (Model(), decode))
    local = LocalTranscriber()
    assert local.transcribe(b"x" * 10, "", "") == Transcription("Bonjour, merci.", "fr")
    assert options["vad_filter"] is True  # sinon Whisper invente une phrase sur un silence
    with pytest.raises(AudioTooLong):
        local.transcribe(b"x" * (settings.stt_max_seconds + 10), "", "")
    with pytest.raises(AudioUnreadable):
        local.transcribe(b"casse", "", "")


def test_local_engine_only_keeps_the_languages_of_the_candidates(monkeypatch):
    asked = []

    class Model:
        def transcribe(self, audio, language=None, **_):
            asked.append(language)
            info = SimpleNamespace(language=language or "fa", all_language_probs=[("fa", 0.5), ("ar", 0.3), ("fr", 0.1)])
            return iter([SimpleNamespace(text="باش ندفع")]), info

    monkeypatch.setattr(speech, "load_model", lambda _name: (Model(), lambda *_a, **_k: [0.0]))
    monkeypatch.setattr(settings, "stt_model_tn", "")
    assert LocalTranscriber().transcribe(b"x", "", "") == Transcription("باش ندفع", "ar")
    assert asked == [None, "ar"]


@pytest.mark.parametrize(("heard", "expected"), [("fr", ["small"]), ("ar", ["small", "tunisien"]), ("fa", ["small", "tunisien"])])
def test_tunisian_goes_to_its_own_model(monkeypatch, heard, expected):
    used = []

    def load(name):
        def transcribe(audio, language=None, **_):
            used.append(name)
            return iter([SimpleNamespace(text=name)]), SimpleNamespace(
                language=language or heard, all_language_probs=[("fa", 0.5), ("ar", 0.4)])
        return SimpleNamespace(transcribe=transcribe), lambda *_a, **_k: [0.0]

    monkeypatch.setattr(speech, "load_model", load)
    monkeypatch.setattr(settings, "stt_model", "small")
    monkeypatch.setattr(settings, "stt_model_tn", "tunisien")
    assert LocalTranscriber().transcribe(b"x", "", "").text == expected[-1]
    assert used == expected


def test_real_decoder_reads_a_wav_and_rejects_noise(monkeypatch):
    """Vrai décodeur quand faster-whisper est installé (facultatif, absent de la CI) ; modèle simulé."""
    decode_audio = pytest.importorskip("faster_whisper.audio").decode_audio
    seen = []
    model = SimpleNamespace(transcribe=lambda audio, **_: (seen.append(len(audio)) or iter([]), SimpleNamespace(language="fr")))
    monkeypatch.setattr(speech, "load_model", lambda _name: (model, decode_audio))
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(8000), w.writeframes(b"\x00\x00" * 8000)
    assert LocalTranscriber().transcribe(buffer.getvalue(), "", "") == Transcription("")
    assert abs(seen[0] - 16_000) < 200  # une seconde, ramenée à 16 kHz
    with pytest.raises(AudioUnreadable):
        LocalTranscriber().transcribe(WEBM, "", "")


def test_openai_compatible_provider(monkeypatch):
    monkeypatch.setattr(settings, "stt_provider", "openai")
    sent = {}

    def fake_post(url, headers, files, data, timeout):
        sent.update(url=url, files=files, data=data)
        return httpx.Response(200, json={"text": " Bonjour ", "language": "fr"}, request=httpx.Request("POST", url))

    monkeypatch.setattr(speech.httpx, "post", fake_post)
    transcriber = get_transcriber()
    assert isinstance(transcriber, ApiTranscriber)
    assert transcriber.transcribe(WEBM, "message.webm", "audio/webm") == Transcription("Bonjour", "fr")
    assert sent["url"].endswith("/audio/transcriptions") and sent["files"]["file"][1] == WEBM

    def failing_post(*_args, **_kwargs):
        raise httpx.ConnectError("refusé")

    monkeypatch.setattr(speech.httpx, "post", failing_post)
    with pytest.raises(SpeechUnavailable):
        transcriber.transcribe(WEBM, "message.webm", "audio/webm")
