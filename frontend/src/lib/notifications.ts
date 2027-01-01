import { api } from "./api";

export type AppNotification = {
  id: number;
  application_id: string | null;
  type: string;
  subject: string;
  body: string;
  scheduled_for: string;
  read_at: string | null;
};

export const fetchNotifications = () => api.get<AppNotification[]>("/notifications");
export const markNotificationsRead = () => api.post<void>("/notifications/read");

/**
 * Le même texte part par email : ici on retire le « Bonjour … » et la signature, et le lien devient un vrai lien
 * vers un écran de l'application (jamais une adresse extérieure).
 */
export function forScreen(body: string): { text: string; path: string | null } {
  const blocks = body.split("\n\n");
  const link = blocks.findIndex((b) => /^https?:\/\/\S+$/.test(b));
  if (link < 0) return { text: body, path: null };
  return { text: blocks.slice(1, link).join("\n\n"), path: new URL(blocks[link]).pathname };
}
