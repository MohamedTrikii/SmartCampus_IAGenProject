import { describe, expect, it } from "vitest";
import type { ChatMessage } from "./api";
import { keepSources, sourceLabel } from "./answer";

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
