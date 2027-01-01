import { describe, expect, it } from "vitest";
import { choiceAnswer, dimensionLabel, Dossier, noQuizReason, Question, quizDossiers, Session, sessionFor, stepKey } from "./qcm";

const question = (question_type: string, options: string[]): Question => ({
  index: 0, dimension: "connaissances", question_type, prompt: "?", options, follow_up_count: 0, follow_up_prompt: null,
});
const dossier = (status: string, id = "a"): Dossier => ({ id, reference: `PRE-${id}`, program_code: "P", status });
const session = (id: string, application_id: string | null, extra: Partial<Session> = {}): Session => ({
  id, application_id, program_code: "P", program_name: "P", status: "en_cours", current_index: 0, total_questions: 5,
  current_question: null, answers: [], ...extra,
});

describe("QCM du candidat (SA-79)", () => {
  it("s'ouvre seulement pour un dossier en attente de QCM", () => {
    expect(quizDossiers([dossier("soumise"), dossier("en_attente_qcm", "b")]).map((d) => d.id)).toEqual(["b"]);
    expect(noQuizReason([])).toContain("préinscription");
    expect(noQuizReason([dossier("soumise")])).toContain("validé");
    expect(noQuizReason([dossier("prete_entretien")])).toContain("terminé");
  });

  it("envoie le texte des options quand il n'est pas ambigu", () => {
    expect(choiceAnswer(question("choix_unique", ["Analyse et conception", "Test"]), [0])).toBe("Analyse et conception");
    expect(choiceAnswer(question("choix_multiple", ["HTTP", "DNS", "TCP"]), [2, 0])).toBe("HTTP, TCP");
  });

  it("envoie les lettres si une option contient un séparateur du backend", () => {
    expect(choiceAnswer(question("choix_multiple", ["Analyse et conception", "Test", "A, B"]), [0, 2])).toBe("a, c");
  });

  it("reprend la session du dossier, sinon celle sans dossier, jamais celle d'un autre", () => {
    const d = dossier("en_attente_qcm");
    expect(sessionFor(d, [session("1", null), session("2", "a")])?.id).toBe("2");
    expect(sessionFor(d, [session("1", null)])?.id).toBe("1");
    expect(sessionFor(d, [session("3", "autre")])).toBeUndefined();
    expect(sessionFor(d, [session("4", null, { total_questions: 1 })])).toBeUndefined();
  });

  it("le repère change après une relance ou une nouvelle question", () => {
    const q = question("ouverte", []);
    const start = stepKey(session("1", "a", { current_question: q }));
    expect(stepKey(session("1", "a", { current_question: { ...q, follow_up_count: 1 } }))).not.toBe(start);
    expect(stepKey(session("1", "a", { current_index: 1, current_question: q }))).not.toBe(start);
  });

  it("garde une dimension inconnue lisible", () => {
    expect(dimensionLabel("accompagnement")).toBe("Besoins d'accompagnement");
    expect(dimensionLabel("autre_theme")).toBe("autre theme");
  });
});
