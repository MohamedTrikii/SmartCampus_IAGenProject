import { describe, expect, it } from "vitest";
import type { ChatMessage } from "./api";
import { CANCEL_WORD, CONFIRM_WORD, actionState, keepSources, sourceHref, sourceLabel } from "./answer";

const source = { ref: 1, document_id: "d1", titre: "Guide des inscriptions", version: "2026", page: 4, section: "Calendrier" };

describe("sourceLabel", () => {
  it("donne le titre, la page, la section et la version", () => {
    expect(sourceLabel(source)).toBe("Guide des inscriptions — p. 4, Calendrier (version 2026)");
  });

  it("n'affiche que ce qui est connu", () => {
    expect(sourceLabel({ ref: 2, document_id: "d2", titre: "FAQ" })).toBe("FAQ");
    expect(sourceLabel({ ref: 3, document_id: "d3", titre: "Règlement", page: 0 })).toBe("Règlement — p. 0");
  });
});

describe("sourceHref", () => {
  it("ouvre la page du site, ou le PDF à la page citée", () => {
    expect(sourceHref({ ...source, url: "https://iit.tn/inscriptions/" })).toBe("https://iit.tn/inscriptions/");
    expect(sourceHref({ ...source, url: "https://iit.tn/guide.pdf" })).toBe("https://iit.tn/guide.pdf#page=4");
  });

  it("ne donne aucun lien sans adresse web", () => {
    expect(sourceHref(source)).toBeNull();
    expect(sourceHref({ ...source, url: "javascript:alert(1)" })).toBeNull();
  });
});

describe("keepSources", () => {
  const server: ChatMessage[] = [
    { role: "user", content: "Quand ouvrent les inscriptions ?" },
    { role: "assistant", content: "En juillet [1]." },
  ];

  it("reprend les sources gardées sur l'appareil pour le même message", () => {
    const cached: ChatMessage[] = [server[0], { ...server[1], sources: [source] }];
    expect(keepSources(server, cached)[1].sources).toEqual([source]);
  });

  it("ignore un message différent ou l'absence de cache", () => {
    const cached: ChatMessage[] = [server[0], { role: "assistant", content: "Autre réponse [1].", sources: [source] }];
    expect(keepSources(server, cached)[1].sources).toBeUndefined();
    expect(keepSources(server, undefined)).toBe(server);
  });

  it("reprend aussi la démarche qui demandait un compte (SA-84)", () => {
    const cached: ChatMessage[] = [server[0], { ...server[1], loginRequired: "preinscription" }];
    const kept = keepSources(server, cached);
    expect(kept[1].loginRequired).toBe("preinscription");
    expect(kept[1].sources).toBeUndefined();
    expect(kept[0]).toEqual(server[0]);
  });
});

describe("actionState (boutons Confirmer / Annuler, SA-83)", () => {
  const now = Date.parse("2026-12-25T10:00:00Z");
  const question: ChatMessage = { role: "user", content: "réserve-moi lundi 10h" };
  const proposal = (expiresAt: string): ChatMessage => ({
    role: "assistant",
    content: "Je réserve le lundi 10h : tu confirmes ?",
    pendingAction: { name: "book_appointment", expiresAt },
  });

  it("affiche les boutons sous la dernière réponse tant que l'action est valable", () => {
    const messages = [question, proposal("2026-12-25T10:10:00Z")];
    expect(actionState(messages, 1, now)).toBe("actionable");
    expect(actionState(messages, 0, now)).toBeNull(); // message du candidat
  });

  it("signale une proposition expirée ou mal datée", () => {
    expect(actionState([question, proposal("2026-12-25T09:59:00Z")], 1, now)).toBe("expired");
    expect(actionState([question, proposal("pas une date")], 1, now)).toBe("expired");
  });

  it("n'affiche plus rien après un autre message : le backend a abandonné l'action", () => {
    const messages = [question, proposal("2026-12-25T10:10:00Z"), { role: "user", content: "et la prépa ?" } as ChatMessage];
    expect(actionState(messages, 1, now)).toBeNull();
    expect(actionState([question, { role: "assistant", content: "Bonjour" }], 1, now)).toBeNull();
  });

  it("garde l'action proposée dans l'historique de l'appareil", () => {
    const server: ChatMessage[] = [question, { role: "assistant", content: proposal("x").content }];
    expect(keepSources(server, [question, proposal("2026-12-25T10:10:00Z")])[1].pendingAction?.name).toBe("book_appointment");
  });

  it("envoie des mots que le backend reconnaît", () => {
    expect([CONFIRM_WORD, CANCEL_WORD]).toEqual(["Confirmer", "Annuler"]); // voir test_button_labels_are_understood_by_the_backend
  });
});
