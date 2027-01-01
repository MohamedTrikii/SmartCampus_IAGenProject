// QCM et questions d'entretien du candidat (SA-79) : une question à la fois, réponses enregistrées par le backend.
// La note et la synthèse sont destinées aux responsables : l'écran du candidat ne les affiche pas.
import { api } from "./api";

export type Question = {
  index: number;
  dimension: string;
  question_type: string;
  prompt: string;
  options: string[];
  follow_up_count: number;
  follow_up_prompt: string | null;
};
export type Session = {
  id: string;
  program_code: string;
  program_name: string;
  application_id: string | null;
  status: string;
  current_index: number;
  total_questions: number;
  current_question: Question | null;
  answers: { question_index: number; answer_text: string }[];
};
export type Dossier = { id: string; reference: string; program_code: string | null; status: string };

export const DIMENSIONS: Record<string, string> = {
  connaissances: "Connaissances",
  motivation: "Motivation",
  accompagnement: "Besoins d'accompagnement",
};
export const dimensionLabel = (d: string) => DIMENSIONS[d] ?? d.replaceAll("_", " ");

/** Reconnue par le backend comme une absence de réponse, sans être jugée « non fiable ». */
export const DONT_KNOW = "je ne sais pas";
export const ANSWER_MAX = 5000;

export const quizDossiers = (dossiers: Dossier[]) => dossiers.filter((d) => d.status === "en_attente_qcm" && d.program_code);

/** Minimum du backend pour un QCM lié à un dossier (MIN_DOSSIER_QUESTIONS) : une session plus courte n'est pas reprise. */
const MIN_QUESTIONS = 5;

/** Session à reprendre : celle du dossier, sinon une session commencée dans le chat sans dossier. */
export function sessionFor(dossier: Dossier, sessions: Session[]): Session | undefined {
  const active = sessions.filter(
    (s) => s.status === "en_cours" && s.program_code === dossier.program_code && s.total_questions >= MIN_QUESTIONS,
  );
  return active.find((s) => s.application_id === dossier.id) ?? active.find((s) => s.application_id === null);
}

export function noQuizReason(dossiers: Dossier[]): string {
  if (dossiers.some((d) => ["qcm_termine", "prete_entretien", "entretien_planifie"].includes(d.status)))
    return "Votre QCM est terminé. Vous pouvez suivre la suite dans Rendez-vous.";
  if (dossiers.length === 0) return "Commencez par une préinscription : le QCM s'ouvre quand un responsable a validé votre dossier.";
  return "Le QCM s'ouvre quand un responsable a validé votre dossier de préinscription.";
}

/**
 * Texte envoyé au backend. Pour un choix multiple, il découpe la réponse sur « , », « ; » et « et » : si une option
 * contient un de ces séparateurs, on envoie les lettres (a, b, c…), qu'il sait relire.
 */
export function choiceAnswer(question: Question, selected: number[]): string {
  const picked = [...selected].sort((a, b) => a - b);
  if (question.question_type !== "choix_multiple") return question.options[picked[0]] ?? "";
  const ambiguous = question.options.some((o) => /[,;\n]|\s+et\s+/i.test(o));
  return picked.map((i) => (ambiguous ? String.fromCharCode(97 + i) : question.options[i])).join(", ");
}

/** Repère de l'étape : change dès qu'une réponse a été prise en compte (question suivante ou relance). */
export const stepKey = (s: Session) =>
  `${s.id}:${s.status}:${s.current_index}:${s.current_question?.follow_up_count ?? 0}`;

export const fetchDossiers = () => api.get<Dossier[]>("/applications");
export const fetchSessions = () => api.get<Session[]>("/interviews/sessions?status=en_cours");
export const fetchSession = (id: string) => api.get<Session>(`/interviews/sessions/${id}`);
export const startSession = (dossier: Dossier) =>
  api.post<Session>("/interviews/sessions", {
    program_code: dossier.program_code,
    application_reference: dossier.reference,
  });
export const sendAnswer = (id: string, answer: string) =>
  api.post<{ action: string; session: Session }>(`/interviews/sessions/${id}/answers`, { answer_text: answer });
