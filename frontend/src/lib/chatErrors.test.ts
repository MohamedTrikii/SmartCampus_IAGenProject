import { describe, expect, it } from "vitest";
import { ApiError } from "./api";
import { MESSAGE_MAX_LENGTH, describeChatError } from "./chatErrors";

describe("describeChatError", () => {
  it("propose de réessayer quand l'assistant est indisponible, sans perdre le message", () => {
    const info = describeChatError(new ApiError("LLM indisponible", 503, "LLM_UNAVAILABLE"));
    expect(info.retryable).toBe(true);
    expect(info.message).toContain("momentanément indisponible");
    expect(info.message).toContain("n'est pas perdu");
  });

  it("explique un serveur injoignable", () => {
    const info = describeChatError(new ApiError("Serveur injoignable", 0, "NETWORK_ERROR"));
    expect(info).toEqual({ message: "Serveur injoignable : vérifiez votre connexion internet, puis réessayez.", retryable: true });
  });

  it("réessaie après une erreur du serveur, pas après un message refusé", () => {
    expect(describeChatError(new ApiError("Erreur 500", 500, "ERROR")).retryable).toBe(true);
    const refused = describeChatError(new ApiError("Message : trop long", 422, "VALIDATION_ERROR"));
    expect(refused.retryable).toBe(false);
    expect(refused.message).toContain(String(MESSAGE_MAX_LENGTH));
  });

  it("propose de réessayer quand la limite de messages est atteinte", () => {
    const info = describeChatError(new ApiError("Trop de requêtes", 429, "RATE_LIMITED"));
    expect(info.retryable).toBe(true);
    expect(info.message).toContain("attendez une minute");
  });

  it("demande de se reconnecter quand la session a changé", () => {
    const info = describeChatError(new ApiError("Cette session appartient à un compte", 401, "LOGIN_REQUIRED"));
    expect(info.retryable).toBe(false);
    expect(info.message).toContain("reconnectez-vous");
  });

  it("garde le message du backend pour les autres cas, et couvre une erreur inconnue", () => {
    expect(describeChatError(new ApiError("Conversation introuvable", 404, "CONVERSATION_NOT_FOUND"))).toEqual({
      message: "Conversation introuvable",
      retryable: false,
    });
    expect(describeChatError(new TypeError("boom")).retryable).toBe(true);
  });
});
