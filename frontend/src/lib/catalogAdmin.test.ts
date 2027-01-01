import { describe, expect, it } from "vitest";
import {
  buildProgramCoursesPayload,
  canAccessCatalogAdmin,
  canEditProgramCourses,
  canTriggerSync,
  emptyCourseDraft,
  toCourseDraft,
} from "./catalogAdmin";

describe("règles et helpers de gestion du catalogue (SA-96)", () => {
  it("restreint la consultation admin aux rôles autorisés et la synchro à l'admin", () => {
    expect(canAccessCatalogAdmin("admin")).toBe(true);
    expect(canAccessCatalogAdmin("academic_iit")).toBe(true);
    expect(canAccessCatalogAdmin("academic_isb")).toBe(true);
    expect(canAccessCatalogAdmin("direction")).toBe(true);
    expect(canAccessCatalogAdmin("candidate")).toBe(false);
    expect(canAccessCatalogAdmin(null)).toBe(false);

    expect(canTriggerSync("admin")).toBe(true);
    expect(canTriggerSync("academic_iit")).toBe(false);
    expect(canTriggerSync("direction")).toBe(false);
  });

  it("applique le périmètre établissement pour la correction des matières", () => {
    expect(canEditProgramCourses("admin", "ISB")).toBe(true);
    expect(canEditProgramCourses("academic_iit", "IIT")).toBe(true);
    expect(canEditProgramCourses("academic_iit", "ISB")).toBe(false);
    expect(canEditProgramCourses("academic_isb", "ISB")).toBe(true);
    expect(canEditProgramCourses("direction", "IIT")).toBe(false);
  });

  it("prépare et valide le payload PUT /programs/{code}/courses", () => {
    const draft = toCourseDraft({
      id: 12,
      code: "GI-S1-ALGO",
      name: "Algorithmique",
      semester: "S1",
      description: "Graphes et complexité",
      competencies: ["Concevoir", "Analyser"],
      credits: "6",
      hours: "48",
      is_required: true,
      position: 0,
    });

    expect(buildProgramCoursesPayload([draft])).toEqual([
      {
        code: "GI-S1-ALGO",
        name: "Algorithmique",
        semester: "S1",
        description: "Graphes et complexité",
        competencies: ["Concevoir", "Analyser"],
        credits: "6",
        hours: "48",
        is_required: true,
        position: 0,
      },
    ]);

    expect(() => buildProgramCoursesPayload([emptyCourseDraft()])).toThrow("intitulé");
    expect(() => buildProgramCoursesPayload([{ ...draft, credits: "-2" }])).toThrow("crédits");
    expect(() => buildProgramCoursesPayload([{ ...draft, hours: "0" }])).toThrow("volume horaire");
  });

  it("préserve les virgules à l'intérieur d'une compétence (une compétence par ligne)", () => {
    const draft = toCourseDraft({
      id: 13,
      code: "GI-S2-DEV",
      name: "Génie logiciel",
      semester: "S2",
      description: null,
      competencies: ["Concevoir, tester et déployer", "Travailler en équipe"],
      credits: "5",
      hours: "36",
      is_required: true,
      position: 0,
    });

    expect(draft.competenciesText).toBe("Concevoir, tester et déployer\nTravailler en équipe");
    expect(buildProgramCoursesPayload([draft])[0].competencies).toEqual([
      "Concevoir, tester et déployer",
      "Travailler en équipe",
    ]);
  });
});
