import { describe, expect, it } from "vitest";
import { ApiError } from "./api";
import { addTranscript, describeMicError, describeVoiceError, formatSeconds } from "./voice";

describe("message vocal", () => {
  it("ajoute la transcription sans effacer le texte déjà écrit", () => {
    expect(addTranscript("", " Bonjour ", 100)).toBe("Bonjour");
    expect(addTranscript("Bonjour, ", "je cherche une licence", 100)).toBe("Bonjour, je cherche une licence");
    expect(addTranscript("abc", "def", 5)).toBe("abc d");
  });

  it("affiche la durée", () => {
    expect([0, 9, 65].map(formatSeconds)).toEqual(["0:00", "0:09", "1:05"]);
  });

  it("explique les erreurs du micro et de la transcription", () => {
    expect(describeMicError({ name: "NotAllowedError" })).toContain("autorisez-le");
    expect(describeMicError({ name: "NotFoundError" })).toContain("Aucun micro");
    expect(describeMicError(null)).toContain("ne répond pas");
    expect(describeVoiceError(new ApiError("Aucune parole entendue", 422, "NO_SPEECH"))).toBe("Aucune parole entendue");
    expect(describeVoiceError(new ApiError("x", 429))).toContain("attendez une minute");
    expect(describeVoiceError(new ApiError("x", 0))).toContain("injoignable");
    expect(describeVoiceError(new Error("x"))).toContain("Réessayez");
  });
});
