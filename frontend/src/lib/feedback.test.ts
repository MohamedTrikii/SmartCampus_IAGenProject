import { describe, expect, it } from "vitest";
import type { ChatMessage } from "./api";
import { canJudge, nextFeedback, summary, withFeedback } from "./feedback";

const answer: ChatMessage = { id: "a", role: "assistant", content: "667 TND" };

describe("avis sur une réponse", () => {
  it("seule une réponse enregistrée peut être jugée", () => {
    expect(canJudge(answer)).toBe(true);
    expect(canJudge({ role: "assistant", content: "Ahla !" })).toBe(false); // accueil
    expect(canJudge({ ...answer, role: "user" })).toBe(false);
    expect(canJudge({ ...answer, pendingAction: { name: "x", expiresAt: "2027-01-01" } })).toBe(false);
  });

  it("un deuxième clic retire l'avis, l'autre bouton le change", () => {
    expect(nextFeedback(null, "up")).toBe("up");
    expect(nextFeedback("up", "up")).toBeNull();
    expect(nextFeedback("up", "down")).toBe("down");
  });

  it("change seulement la réponse jugée", () => {
    const other = { ...answer, id: "b" };
    expect(withFeedback([answer, other], "b", "down")).toEqual([answer, { ...other, feedback: "down" }]);
  });

  it("résume les avis", () => {
    expect(summary({ up: 9, down: 3 })).toBe("12 avis, dont 75 % positifs");
    expect(summary({ up: 0, down: 0 })).toBe("Aucun avis pour le moment.");
  });
});
