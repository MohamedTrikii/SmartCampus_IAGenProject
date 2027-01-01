import { describe, expect, it } from "vitest";
import {
  Course,
  durationLabel,
  Fee,
  feesNotes,
  feeStatus,
  filterPrograms,
  filtersFromQuery,
  filtersToQuery,
  formatDecimal,
  groupBySemester,
  levelLabel,
  listHref,
  NO_FILTERS,
  officialLink,
  programHref,
  ProgramSummary,
  rememberFilters,
  requirementLines,
  UNOFFICIAL_FEES_NOTE,
} from "./formations";
import { FEES_NOTE } from "./orientation";

const program = (code: string, name: string, level: string, institution: string): ProgramSummary => ({
  code,
  name,
  level,
  duration_years: null,
  institution: { code: institution, name: institution, city: null },
});
const PROGRAMS = [
  program("IIT-ING-GC", "Génie civil", "ingenieur", "IIT"),
  program("IIT-LIC-INFO", "Licence en informatique", "licence", "IIT"),
  program("ISB-LIC-TEST", "Licence de test", "licence", "ISB"),
];
const codes = (items: ProgramSummary[]) => items.map((p) => p.code);

const course = (name: string, position: number, semester: string | null): Course => ({
  id: position,
  code: null,
  name,
  semester,
  description: null,
  competencies: [],
  credits: null,
  hours: null,
  is_required: true,
  position,
});

describe("filtres du catalogue (SA-86)", () => {
  it("sans filtre, garde toutes les formations", () => {
    expect(filterPrograms(PROGRAMS, NO_FILTERS)).toHaveLength(3);
  });

  it("combine établissement et niveau", () => {
    expect(codes(filterPrograms(PROGRAMS, { ...NO_FILTERS, institution: "IIT", level: "licence" }))).toEqual([
      "IIT-LIC-INFO",
    ]);
  });

  it("cherche sans accents ni majuscules, dans le nom et le code", () => {
    expect(codes(filterPrograms(PROGRAMS, { ...NO_FILTERS, search: "  GENIE Civil " }))).toEqual(["IIT-ING-GC"]);
    expect(codes(filterPrograms(PROGRAMS, { ...NO_FILTERS, search: "lic-info" }))).toEqual(["IIT-LIC-INFO"]);
    expect(filterPrograms(PROGRAMS, { ...NO_FILTERS, search: "médecine" })).toEqual([]);
  });

  it("garde les filtres dans l'adresse", () => {
    const filters = { institution: "IIT", level: "ingenieur", search: "génie civil" };
    expect(filtersFromQuery(filtersToQuery(filters))).toEqual(filters);
    expect(filtersToQuery(NO_FILTERS)).toBe("");
    expect(filtersFromQuery("")).toEqual(NO_FILTERS);

    expect(listHref()).toBe("/formations");
    rememberFilters({ ...NO_FILTERS, level: "licence" });
    expect(listHref()).toBe("/formations?niveau=licence");
  });
});

describe("fiche formation (SA-86)", () => {
  it("une durée absente n'est pas inventée", () => {
    expect(durationLabel(null)).toBe("non communiquée");
    expect(durationLabel(1)).toBe("1 an");
    expect(durationLabel(3)).toBe("3 ans");
  });

  it("affiche les décimaux en français sans abîmer les entiers", () => {
    expect(formatDecimal("12.50")).toBe("12,5");
    expect(formatDecimal("10.00")).toBe("10");
    expect(formatDecimal("10")).toBe("10");
  });

  it("liste seulement les conditions publiées", () => {
    expect(requirementLines({ bac_sections: [], min_average: null, required_diploma: null, notes: null })).toEqual([]);
    expect(
      requirementLines({ bac_sections: ["A", "B"], min_average: "12.50", required_diploma: null, notes: "Sur dossier" }),
    ).toEqual(["Sections du bac : A, B", "Moyenne minimale : 12,5 / 20", "Sur dossier"]);
  });

  it("range les matières par semestre, sans semestre à la fin", () => {
    const groups = groupBySemester([course("C", 2, "S2"), course("X", 0, null), course("A", 1, "S1"), course("D", 3, "S1")]);
    expect(groups.map((g) => [g.semester, g.courses.map((c) => c.name)])).toEqual([
      ["S1", ["A", "D"]],
      ["S2", ["C"]],
      [null, ["X"]],
    ]);
  });

  it("ne présente jamais un montant non officiel comme officiel", () => {
    const fee = (is_official: boolean): Fee => ({
      academic_year: "test",
      fee_type: "inscription",
      amount: "1.00",
      currency: "TND",
      is_official,
    });
    expect(feeStatus(fee(true))).toBe("Officiel");
    expect(feeStatus(fee(false))).toBe("Non officiel");
    expect(feesNotes([fee(true)])).toEqual([FEES_NOTE]);
    expect(feesNotes([fee(false)])).toEqual([UNOFFICIAL_FEES_NOTE]);
    expect(feesNotes([fee(true), fee(false)])).toEqual([FEES_NOTE, UNOFFICIAL_FEES_NOTE]);
    expect(feesNotes([])).toEqual([]);
  });

  it("n'accepte qu'une adresse web comme source officielle", () => {
    expect(officialLink("https://exemple.tn/formation")).toBe("https://exemple.tn/formation");
    expect(officialLink("javascript:alert(1)")).toBeNull();
    expect(officialLink(null)).toBeNull();
  });

  it("encode le code dans le lien et garde un niveau inconnu lisible", () => {
    expect(programHref("IIT LIC/1")).toBe("/formations/IIT%20LIC%2F1");
    expect(levelLabel("ingenieur")).toBe("Ingénierie");
    expect(levelLabel("doctorat")).toBe("doctorat");
  });
});
