import { describe, expect, it } from "vitest";
import {
  Appointment, appointmentLabel, bookableDossiers, canCancel, canMove, dayLabel, Dossier, groupByDay, isLink, notBookableReason, Slot,
  splitAppointments, timeRange,
} from "./rendezVous";

const dossier = (id: string, status: string): Dossier => ({ id, reference: `PRE-${id}`, program_code: null, status });
const appointment = (application_id: string, status: string, day = "2027-02-01"): Appointment => ({
  id: `${application_id}-${status}`, application_id, slot_id: 1, status, location: null,
  starts_at: `${day}T09:00:00Z`, ends_at: `${day}T09:30:00Z`,
});
const slot = (id: number, starts_at: string, ends_at = starts_at): Slot => ({ id, starts_at, ends_at, location: null });

describe("rendez-vous (SA-90)", () => {
  it("seul un dossier prêt et sans rendez-vous actif peut réserver", () => {
    const dossiers = [dossier("a", "prete_entretien"), dossier("b", "soumise"), dossier("c", "prete_entretien")];
    expect(bookableDossiers(dossiers, [appointment("a", "confirme")]).map((d) => d.id)).toEqual(["c"]);
    expect(bookableDossiers(dossiers, [appointment("a", "annule")]).map((d) => d.id)).toEqual(["a", "c"]);
  });

  it("explique pourquoi la réservation est fermée", () => {
    expect(notBookableReason([])).toContain("préinscription");
    expect(notBookableReason([dossier("a", "entretien_planifie")])).toContain("déjà planifié");
    expect(notBookableReason([dossier("a", "soumise")])).toContain("QCM");
  });

  it("affiche l'heure de Tunis (UTC+1), avec ou sans fuseau dans la date", () => {
    expect(timeRange(slot(1, "2027-02-01T09:00:00Z", "2027-02-01T09:30:00Z"))).toBe("10:00 – 10:30");
    expect(timeRange(slot(1, "2027-02-01T09:00:00", "2027-02-01T10:30:00+01:00"))).toBe("10:00 – 10:30");
    expect(dayLabel("2027-02-01T23:30:00Z")).toBe("mardi 2 février 2027");
  });

  it("range les créneaux par jour, du plus proche au plus lointain", () => {
    const groups = groupByDay([slot(3, "2027-02-02T08:00:00Z"), slot(2, "2027-02-01T10:00:00Z"), slot(1, "2027-02-01T08:00:00Z")]);
    expect(groups.map((g) => g.slots.map((s) => s.id))).toEqual([[1, 2], [3]]);
  });

  it("permet de changer la date ou d'annuler seulement avant le début", () => {
    const [before, after] = [new Date("2027-02-01T08:00:00Z"), new Date("2027-02-01T09:10:00Z")];
    const a = { ...appointment("a", "en_attente"), reschedules_left: 1 };
    expect([canMove(a, before), canCancel(a, before)]).toEqual([true, true]);
    expect([canMove(a, after), canCancel(a, after)]).toEqual([false, false]);
    expect([canMove({ ...a, reschedules_left: 0 }, before), canCancel({ ...a, reschedules_left: 0 }, before)]).toEqual([false, true]);
    expect(canCancel({ ...a, status: "annule" }, before)).toBe(false);
  });

  it("sépare les rendez-vous à venir des passés et annulés", () => {
    const now = new Date("2027-02-01T12:00:00Z");
    const list = [appointment("a", "confirme"), appointment("b", "en_attente", "2027-02-03"), appointment("c", "annule", "2027-02-03")];
    const { upcoming, past } = splitAppointments(list, now);
    expect(upcoming.map((a) => a.application_id)).toEqual(["b"]);
    expect(past.map((a) => a.application_id)).toEqual(["a", "c"]);
  });

  it("ne rend cliquable qu'une adresse web", () => {
    expect(isLink("https://visio.exemple.tn/x")).toBe(true);
    expect(isLink("Salle 3")).toBe(false);
    expect(isLink("javascript:alert(1)")).toBe(false);
    expect(appointmentLabel("confirme")).toBe("Confirmé");
  });
});
