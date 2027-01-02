// Avis 👍 / 👎 sur les réponses du chat (SA-58).
import type { ChatMessage, Feedback } from "./api";
import { api } from "./api";

export type FeedbackItem = {
  message_id: string;
  question: string | null;
  reply: string;
  language: string | null;
  model: string | null;
  feedback: Feedback;
  feedback_at: string;
};
export type FeedbackReport = { up: number; down: number; items: FeedbackItem[] };

export const fetchFeedback = (value: Feedback) => api.get<FeedbackReport>(`/admin/chat-feedback?value=${value}`);

/** Une réponse enregistrée sur le serveur peut être jugée ; pas l'accueil ni une question de confirmation. */
export const canJudge = (m: ChatMessage): boolean => m.role === "assistant" && !!m.id && !m.pendingAction;

/** Cliquer une deuxième fois sur le même bouton retire l'avis. */
export const nextFeedback = (current: Feedback | null | undefined, clicked: Feedback): Feedback | null =>
  current === clicked ? null : clicked;

export const withFeedback = (messages: ChatMessage[], id: string, feedback: Feedback | null): ChatMessage[] =>
  messages.map((m) => (m.id === id ? { ...m, feedback } : m));

/** « 12 avis, dont 75 % positifs » */
export function summary({ up, down }: Pick<FeedbackReport, "up" | "down">): string {
  const total = up + down;
  return total ? `${total} avis, dont ${Math.round((100 * up) / total)} % positifs` : "Aucun avis pour le moment.";
}
