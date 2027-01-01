// Message vocal : règles sans React, testées à part (voice.test.ts).
import { ApiError } from "./api";

/** La transcription s'ajoute à ce qui est déjà écrit : dicter n'efface jamais le texte du candidat. */
export function addTranscript(current: string, transcript: string, maxLength: number): string {
  return [current.trim(), transcript.trim()].filter(Boolean).join(" ").slice(0, maxLength);
}

export const formatSeconds = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

/** Le micro a été refusé, est absent ou déjà pris par un autre logiciel. */
export function describeMicError(error: unknown): string {
  const name = (error as { name?: string } | null)?.name;
  if (name === "NotAllowedError" || name === "SecurityError")
    return "Micro refusé : autorisez-le dans votre navigateur (icône à gauche de l'adresse), ou écrivez votre message.";
  if (name === "NotFoundError") return "Aucun micro trouvé : branchez-en un, ou écrivez votre message.";
  return "Le micro ne répond pas : il est peut-être utilisé par un autre logiciel.";
}

export function describeVoiceError(error: unknown): string {
  if (!(error instanceof ApiError)) return "La transcription a échoué. Réessayez, ou écrivez votre message.";
  if (error.status === 0) return "Serveur injoignable : vérifiez votre connexion internet, puis réessayez.";
  if (error.status === 429) return "Vous envoyez beaucoup de messages : attendez une minute, puis réessayez.";
  return error.message; // phrases du backend, déjà écrites pour le candidat
}
