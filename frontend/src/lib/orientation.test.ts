import { describe, expect, it } from "vitest";
import {
  EMPTY_FORM,
  buildProfile,
  feeLabel,
  feePeriod,
  formatAmount,
  formatPercent,
  groupByStatus,
  type ProgramResult,
} from "./orientation";

describe("buildProfile", () => {
  it("n'envoie que les champs remplis", () => {
    expect(buildProfile(EMPTY_FORM)).toEqual({ ok: true, profile: {} });
    expect(buildProfile({ ...EMPTY_FORM, bac_section: "  Mathématiques ", city: "Sfax", payment_mode: "full" })).toEqual({
      ok: true,
      profile: { bac_section: "Mathématiques", city: "Sfax", payment_mode: "full" },
    });
  });

  it("accepte une virgule dans les notes et refuse une note hors de 0 à 20", () => {
    expect(buildProfile({ ...EMPTY_FORM, bac_average: "14,5", math_grade: "0" })).toEqual({
      ok: true,
      profile: { bac_average: 14.5, math_grade: 0 },
    });
    const result = buildProfile({ ...EMPTY_FORM, bac_average: "25", math_grade: "abc" });
    expect(result.ok).toBe(false);
    if (!result.ok) expect(Object.keys(result.errors).sort()).toEqual(["bac_average", "math_grade"]);
  });

  it("vérifie l'année du bac (jusqu'à l'an prochain)", () => {
    expect(buildProfile({ ...EMPTY_FORM, bac_year: "2027" }, 2026)).toEqual({ ok: true, profile: { bac_year: 2027 } });
    for (const year of ["2028", "1985", "2026.5"]) {
      expect(buildProfile({ ...EMPTY_FORM, bac_year: year }, 2026).ok).toBe(false);
    }
  });

  it("découpe les centres d'intérêt et retire les doublons", () => {
    const result = buildProfile({ ...EMPTY_FORM, interests: "informatique, génie civil;informatique\n , " });
    expect(result).toEqual({ ok: true, profile: { interests: ["informatique", "génie civil"] } });
  });
});

describe("groupByStatus", () => {
  const program = (code: string, status: ProgramResult["status"]): ProgramResult => ({
    code, name: code, institution: "IIT", status, reasons: [], missing_fields: [], fees: [], possible_discounts: [],
  });

  it("range éligible → à compléter → non éligible et retire les groupes vides", () => {
    const groups = groupByStatus([program("A", "non_eligible"), program("B", "eligible"), program("C", "eligible")]);
    expect(groups.map((g) => [g.status, g.programs.map((p) => p.code)])).toEqual([
      ["eligible", ["B", "C"]],
      ["non_eligible", ["A"]],
    ]);
    expect(groupByStatus([])).toEqual([]);
  });

  it("ne présente jamais comme accessible une formation sans condition saisie", () => {
    const groups = groupByStatus([{ ...program("A", "eligible"), has_conditions: false }, program("B", "eligible")]);
    expect(groups.map((g) => [g.status, g.programs.map((p) => p.code)])).toEqual([
      ["eligible", ["B"]],
      ["sans_condition", ["A"]],
    ]);
  });
});

describe("formatage des frais", () => {
  it("formate les montants sans arrondi flottant", () => {
    expect(formatAmount("1000.00")).toBe("1\u202f000,00 TND");
    expect(formatAmount("900.10", "EUR")).toBe("900,10 EUR");
    expect(formatAmount("1234567")).toBe("1\u202f234\u202f567 TND");
  });

  it("n'invente rien quand le montant manque", () => {
    expect(formatAmount(null)).toBe("non communiqué");
    expect(formatAmount("abc")).toBe("non communiqué");
  });

  it("formate les pourcentages", () => {
    expect(formatPercent("10.00")).toBe("10 %");
    expect(formatPercent("12.50")).toBe("12,5 %");
    expect(formatPercent("100")).toBe("100 %");
  });

  it("donne un libellé lisible aux types de frais du catalogue", () => {
    expect(feeLabel("scolarite_9_mois")).toBe("Scolarité");
    expect(feeLabel("scolarite_9_mois_intl")).toBe("Scolarité, étudiants internationaux");
    expect(feeLabel("inscription")).toBe("Inscription");
    expect(feeLabel("inscription_intl")).toBe("Inscription, étudiants internationaux");
    expect(feeLabel("frais_dossier")).toBe("Frais dossier");
  });

  it("recopie la période du site sans calculer de total", () => {
    expect(feePeriod("scolarite_9_mois")).toBe(" / 9 mois");
    expect(feePeriod("scolarite_10_mois_intl")).toBe(" / 10 mois");
    expect(feePeriod("inscription")).toBe("");
  });
});
