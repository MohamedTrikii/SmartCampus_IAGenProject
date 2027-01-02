// Rendez-vous d'entretien du candidat (SA-90) : créneaux libres, réservation, liste de ses rendez-vous.
import { api } from "./api";

export type Slot = { id: number; starts_at: string; ends_at: string; location: string | null };
export type Appointment = Omit<Slot, "id"> & { id: string; application_id: string; slot_id: number; status: string; reschedules_left?: number };
export type Dossier = { id: string; reference: string; program_code: string | null; status: string };

/** Nombre maximal de créneaux renvoyés par l'API (SLOTS_MAX_LIMIT). */
export const SLOTS_LIMIT = 200;

export const APPOINTMENT_STATUS: Record<string, string> = {
  en_attente: "En attente de confirmation",
  confirme: "Confirmé",
  reporte: "Reporté",
  annule: "Annulé",
  termine: "Terminé",
};
export const appointmentLabel = (status: string) => APPOINTMENT_STATUS[status] ?? status;

const ACTIVE = new Set(["en_attente", "confirme", "reporte"]);

/** Dossiers qui peuvent réserver : prêts pour l'entretien et sans rendez-vous actif (mêmes règles que le backend). */
export function bookableDossiers(dossiers: Dossier[], appointments: Appointment[]): Dossier[] {
  const busy = new Set(appointments.filter((a) => ACTIVE.has(a.status)).map((a) => a.application_id));
  return dossiers.filter((d) => d.status === "prete_entretien" && !busy.has(d.id));
}

/** Pourquoi la réservation n'est pas possible maintenant. */
export function notBookableReason(dossiers: Dossier[]): string {
  if (dossiers.length === 0) return "Commencez par une préinscription : le rendez-vous vient après l'étude du dossier et le QCM.";
  if (dossiers.some((d) => d.status === "entretien_planifie")) return "Votre entretien est déjà planifié.";
  return "Aucun de vos dossiers n'est prêt pour un entretien : la réservation s'ouvre après l'étude du dossier et le QCM.";
}

// --- dates : toujours à l'heure de Tunis, celle de l'établissement -----------------
const TIME_ZONE = "Africa/Tunis";
/** Une date sans fuseau est en UTC, comme côté backend (as_aware). */
export const parseDate = (iso: string) => new Date(/(Z|[+-]\d{2}:?\d{2})$/i.test(iso) ? iso : `${iso}Z`);

const dayFormat = new Intl.DateTimeFormat("fr-FR", {
  timeZone: TIME_ZONE, weekday: "long", day: "numeric", month: "long", year: "numeric",
});
const timeFormat = new Intl.DateTimeFormat("fr-FR", { timeZone: TIME_ZONE, hour: "2-digit", minute: "2-digit" });

export const dayLabel = (iso: string) => dayFormat.format(parseDate(iso));
export const timeRange = (item: Pick<Slot, "starts_at" | "ends_at">) =>
  `${timeFormat.format(parseDate(item.starts_at))} – ${timeFormat.format(parseDate(item.ends_at))}`;

export function groupByDay(slots: Slot[]): { day: string; slots: Slot[] }[] {
  const groups = new Map<string, Slot[]>();
  const sorted = [...slots].sort((a, b) => parseDate(a.starts_at).getTime() - parseDate(b.starts_at).getTime());
  for (const slot of sorted) groups.set(dayLabel(slot.starts_at), [...(groups.get(dayLabel(slot.starts_at)) ?? []), slot]);
  return [...groups].map(([day, items]) => ({ day, slots: items }));
}

/** À venir (actifs, pas encore finis) puis passés ou annulés. */
export function splitAppointments(appointments: Appointment[], now = new Date()) {
  const upcoming = appointments.filter((a) => ACTIVE.has(a.status) && parseDate(a.ends_at) > now);
  return { upcoming, past: appointments.filter((a) => !upcoming.includes(a)) };
}

/** Lieu cliquable seulement si c'est une adresse web (visio). */
export const isLink = (location: string | null): location is string => !!location && /^https?:\/\/\S+$/i.test(location);

export const fetchSlots = () => api.get<Slot[]>(`/availability-slots?limit=${SLOTS_LIMIT}`);
export const fetchAppointments = () => api.get<Appointment[]>("/appointments");
export const fetchDossiers = () => api.get<Dossier[]>("/applications");
export const bookSlot = (applicationId: string, slotId: number) =>
  api.post<Appointment>("/appointments", { application_id: applicationId, slot_id: slotId });
export const moveAppointment = (id: string, slotId: number) => api.patch<Appointment>(`/appointments/${id}`, { slot_id: slotId });
export const cancelAppointment = (id: string, reason: string) =>
  api.post<Appointment>(`/appointments/${id}/cancel`, { reason: reason.trim() || null });

/** Avant le début du rendez-vous ; le backend vérifie à nouveau. */
export const canCancel = (a: Appointment, now = new Date()) => ACTIVE.has(a.status) && parseDate(a.starts_at) > now;
export const canMove = (a: Appointment, now = new Date()) => canCancel(a, now) && (a.reschedules_left ?? 0) > 0;
