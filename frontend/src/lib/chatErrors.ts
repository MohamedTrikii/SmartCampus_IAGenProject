// Messages d'erreur du chat (SA-83) : une phrase claire pour le candidat, et si « Réessayer » a un sens.
// Les erreurs de session (expirée, rattachée à un compte) sont déjà réglées par lib/api.ts (withSession).
import { ApiError } from "./api";

export const MESSAGE_MAX_LENGTH = 4000; // limite de POST /chat/messages (ChatIn.message)

export type ChatErrorInfo = { message: string; retryable: boolean };

export function describeChatError(error: unknown): ChatErrorInfo {
  if (!(error instanceof ApiError)) {
    return { message: "Une erreur inattendue est survenue. Réessayez dans un instant.", retryable: true };
  }
  if (error.code === "NETWORK_ERROR" || error.status === 0) {
    return { message: "Serveur injoignable : vérifiez votre connexion internet, puis réessayez.", retryable: true };
  }
  if (error.code === "LLM_UNAVAILABLE") {
    return {
      message: "L'assistant est momentanément indisponible. Votre message n'est pas perdu : réessayez dans un instant.",
      retryable: true,
    };
  }
  if (error.status === 429) {
    return { message: "Vous envoyez beaucoup de messages : attendez une minute, puis réessayez.", retryable: true };
  }
  if (error.status === 422) {
    return {
      message: `Message refusé : il doit contenir entre 1 et ${MESSAGE_MAX_LENGTH} caractères.`,
      retryable: false,
    };
  }
  if (error.status === 401 || error.status === 403) {
    return { message: "Votre session a changé : reconnectez-vous pour continuer cette discussion.", retryable: false };
  }
  if (error.status >= 500) {
    return { message: "Le serveur a rencontré un problème. Réessayez dans un instant.", retryable: true };
  }
  return { message: error.message, retryable: false };
}
