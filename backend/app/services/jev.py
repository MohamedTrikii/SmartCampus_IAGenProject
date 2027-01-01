"""Routage d'intention des messages via TypeSafe Jev."""
import logging
import os
from dataclasses import dataclass
from typing import Any

from app.core.config import settings

log = logging.getLogger(__name__)
INTENTION = "intention"
CHOICES = {"salutation", "humain", "question", "autre"}


@dataclass(frozen=True)
class JevDecision:
    choice: str
    confidence: float


class JevClassifier:
    """Client Jev synchrone. Une clé absente désactive silencieusement le routage."""

    def __init__(self, client_factory=None):
        self.client_factory = client_factory

    def classify(self, message: str) -> JevDecision | None:
        if not os.getenv("TYPESAFE_API_KEY", "").strip():
            return None
        from typesafe_sdk import Choice, RetryPolicy, TypeSafeClient

        client_factory = self.client_factory or TypeSafeClient
        with client_factory(timeout=settings.jev_timeout_s, retry=RetryPolicy(max_retries=0)) as client:
            response = client.system_one(
                state={"message": message},
                questions={INTENTION: Choice(
                    instructions=("Classe le message. 'salutation' seulement si c'est uniquement une formule "
                                  "de salutation, sans demande ni question. Une salutation accompagnée d'une "
                                  "demande est une question. 'humain' si la personne demande explicitement "
                                  "un conseiller ou une personne. Sinon question ou autre."),
                    criteria={"salutation": None, "humain": None, "question": None, "autre": None},
                )},
                timeout=settings.jev_timeout_s,
                retry=RetryPolicy(max_retries=0),
            )
        answer: Any = response.choices[INTENTION]
        choice, confidence = str(answer.choice), float(answer.confidence)
        if choice not in CHOICES or not 0 <= confidence <= 1:
            raise ValueError("Réponse Jev invalide")
        log.info("Jev intention=%s confidence=%.3f", choice, confidence)
        return JevDecision(choice, confidence)
