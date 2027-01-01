import { describe, expect, it } from "vitest";
import { buildProgramQuery, formatCatalogAmount, LEVEL_LABELS } from "./catalog";

describe("catalogue SA-86", () => {
  it("construit les filtres seuls ou combinés", () => {
    expect(buildProgramQuery()).toBe("/programs");
    expect(buildProgramQuery("IIT")).toBe("/programs?institution=IIT");
    expect(buildProgramQuery("iit", "licence")).toBe("/programs?institution=iit&level=licence");
  });

  it("formate les montants sans inventer de valeur", () => {
    expect(formatCatalogAmount("1000.00")).toBe("1\u202f000,00 TND");
    expect(formatCatalogAmount("1234567", "EUR")).toBe("1\u202f234\u202f567 EUR");
    expect(formatCatalogAmount(null)).toBe("Non communiqué");
    expect(formatCatalogAmount("inconnu")).toBe("Non communiqué");
  });

  it("fourne des libellés lisibles pour tous les niveaux backend", () => {
    expect(LEVEL_LABELS.licence).toBe("Licence");
    expect(LEVEL_LABELS.prepa).toBe("Prépa");
    expect(LEVEL_LABELS.ingenieur).toBe("Ingénierie");
    expect(LEVEL_LABELS.master).toBe("Master");
    expect(LEVEL_LABELS.autre).toBe("Autre");
  });
});
