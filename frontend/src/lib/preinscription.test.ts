import { describe, expect, it } from "vitest";
import {
  Application,
  attachmentTypeLabel,
  buildAcademic,
  canChangeProgram,
  canSubmit,
  CONSENT_TEXT,
  CONSENT_VERSION,
  EMPTY_ACADEMIC,
  nextStep,
  restoreAcademic,
  statusLabel,
  submissionBody,
} from "./preinscription";

const application = (status: string): Application => ({
  id: "1",
  reference: "PRE-2027-000001",
  program_id: 1,
  program_code: "IIT-LIC-INFO",
  status,
});

describe("préinscription (SA-89)", () => {
  it("soumet un brouillon ou un dossier à compléter, rien d'autre", () => {
    expect(["brouillon", "complement_demande"].every(canSubmit)).toBe(true);
    expect(["soumise", "en_traitement", "acceptee", "refusee", "inscrit", "abandonnee"].some(canSubmit)).toBe(false);
    expect(canChangeProgram("complement_demande")).toBe(false);
  });

  it("n'envoie la formation que pour un brouillon", () => {
    expect(submissionBody(application("brouillon"), "IIT-PREPA", {})).toEqual({
      program_code: "IIT-PREPA",
      consent: true,
      consent_text_version: CONSENT_VERSION,
      academic: {},
    });
    expect(submissionBody(application("complement_demande"), "IIT-PREPA", {})).not.toHaveProperty("program_code");
  });

  it("la version du consentement tient dans la colonne (20 caractères)", () => {
    expect(CONSENT_VERSION.length).toBeLessThanOrEqual(20);
  });

  it("le consentement cite les pièces jointes", () => {
    for (const piece of ["relevé de notes", "diplôme", "pièce d'identité", "photo"]) expect(CONSENT_TEXT).toContain(piece);
    expect(attachmentTypeLabel("releve_notes")).toBe("Relevé de notes");
  });

  it("reprend les informations enregistrées, sinon les réponses de l'orientation", () => {
    const orientation = { ...EMPTY_ACADEMIC, current_level: "Terminale" };
    expect(restoreAcademic(null, orientation)).toEqual(orientation);
    expect(restoreAcademic({ current_level: "Bac obtenu", bac_average: "14.50" }, orientation)).toEqual({
      ...EMPTY_ACADEMIC,
      current_level: "Bac obtenu",
      bac_average: "14.50",
    });
  });

  it("accepte une moyenne avec virgule et des champs facultatifs vides", () => {
    expect(buildAcademic({ ...EMPTY_ACADEMIC, current_level: " Bac obtenu ", bac_average: "14,5" })).toEqual({
      ok: true,
      academic: { current_level: "Bac obtenu", bac_average: 14.5, bac_section: undefined, bac_year: undefined },
    });
  });

  it("signale toutes les erreurs ensemble", () => {
    const result = buildAcademic({ ...EMPTY_ACADEMIC, bac_average: "25", bac_year: "12" });
    expect(result.ok).toBe(false);
    if (!result.ok) expect(Object.keys(result.errors).sort()).toEqual(["bac_average", "bac_year", "current_level"]);
    expect(buildAcademic({ ...EMPTY_ACADEMIC, current_level: "Terminale", bac_average: "14.555" }).ok).toBe(false);
  });

  it("garde un statut inconnu lisible", () => {
    expect(statusLabel("en_traitement")).toBe("En cours de traitement");
    expect(statusLabel("nouveau")).toBe("nouveau");
    expect(nextStep("nouveau")).toBe("");
  });
});
