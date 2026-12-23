import { describe, expect, it } from "vitest";
import {
  allowedApplicationTargets,
  allowedEquivalenceTargets,
  canDecideEquivalenceReport,
  requiresDecisionComment,
} from "./dossiersAdmin";

describe("règles de suivi des dossiers (SA-97)", () => {
  it("calcule les transitions de préinscription autorisées par rôle", () => {
    expect(allowedApplicationTargets("academic_iit", "soumise")).toEqual(["en_traitement"]);
    expect(allowedApplicationTargets("admin", "en_traitement")).toEqual([
      "complement_demande",
      "en_attente_qcm",
      "refusee",
    ]);
    expect(allowedApplicationTargets("interviewer", "entretien_planifie")).toEqual([
      "acceptee",
      "refusee",
      "complement_demande",
    ]);
    expect(allowedApplicationTargets("direction", "en_traitement")).toEqual([]);
    expect(allowedApplicationTargets("candidate", "soumise")).toEqual([]);
  });

  it("restreint les décisions d'équivalence et de rapport aux responsables", () => {
    expect(allowedEquivalenceTargets("academic_iit", "en_traitement")).toEqual([
      "complement_demande",
      "acceptee",
      "refusee",
    ]);
    expect(allowedEquivalenceTargets("direction", "en_traitement")).toEqual([]);
    expect(allowedEquivalenceTargets("interviewer", "en_traitement")).toEqual([]);

    expect(canDecideEquivalenceReport("admin", "a_examiner")).toBe(true);
    expect(canDecideEquivalenceReport("academic_isb", "a_examiner")).toBe(true);
    expect(canDecideEquivalenceReport("admin", "valide")).toBe(false);
    expect(canDecideEquivalenceReport("direction", "a_examiner")).toBe(false);
  });

  it("exige un commentaire pour un refus", () => {
    expect(requiresDecisionComment("refusee")).toBe(true);
    expect(requiresDecisionComment("refuse")).toBe(true);
    expect(requiresDecisionComment("valide")).toBe(false);
    expect(requiresDecisionComment("en_traitement")).toBe(false);
  });
});
