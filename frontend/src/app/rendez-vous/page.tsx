"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import RoleGuard from "@/components/RoleGuard";
import { pageFor } from "@/lib/navigation";
import {
  Appointment,
  appointmentLabel,
  bookableDossiers,
  bookSlot,
  cancelAppointment,
  canCancel,
  canMove,
  dayLabel,
  Dossier,
  fetchAppointments,
  fetchDossiers,
  fetchSlots,
  groupByDay,
  isLink,
  moveAppointment,
  notBookableReason,
  Slot,
  splitAppointments,
  timeRange,
} from "@/lib/rendezVous";
import styles from "./rendez-vous.module.css";

type Data = { slots: Slot[]; appointments: Appointment[]; dossiers: Dossier[] };

export default function RendezVousPage() {
  return (
    <RoleGuard audience={pageFor("/rendez-vous")!.audience} path="/rendez-vous">
      <RendezVous />
    </RoleGuard>
  );
}

/** Le candidat choisit un créneau libre, confirme, puis suit ses rendez-vous (SA-90). */
function RendezVous() {
  const [data, setData] = useState<Data>();
  const [dossierId, setDossierId] = useState("");
  const [selected, setSelected] = useState<Slot | null>(null);
  const [moving, setMoving] = useState<string | null>(null); // rendez-vous dont on change la date
  const [cancelling, setCancelling] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [notice, setNotice] = useState<string>();
  const confirmRef = useRef<HTMLDivElement>(null);
  const slotsRef = useRef<HTMLHeadingElement>(null);

  const load = useCallback(async () => {
    const [slots, appointments, dossiers] = await Promise.all([fetchSlots(), fetchAppointments(), fetchDossiers()]);
    setData({ slots, appointments, dossiers });
  }, []);

  const firstLoad = useCallback(() => {
    setError(undefined);
    load().catch((e: Error) => setError(e.message));
  }, [load]);
  useEffect(firstLoad, [firstLoad]);

  useEffect(() => {
    if (selected) confirmRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [selected]);

  useEffect(() => {
    if (moving) slotsRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [moving]);

  const movingAppointment = data?.appointments.find((a) => a.id === moving);
  const bookable = data ? bookableDossiers(data.dossiers, data.appointments) : [];
  const dossier = movingAppointment
    ? data?.dossiers.find((d) => d.id === movingAppointment.application_id)
    : bookable.find((d) => d.id === dossierId) ?? bookable[0];

  async function run(action: () => Promise<string>) {
    setBusy(true);
    setError(undefined);
    setNotice(undefined);
    try {
      setNotice(await action());
      setMoving(null);
    } catch (e) {
      setError((e as Error).message);
    }
    window.scrollTo({ top: 0, behavior: "smooth" }); // le résultat s'affiche en haut de la page
    // dans les deux cas l'état a pu changer (créneau pris par quelqu'un d'autre) : on relit tout
    setSelected(null);
    setCancelling(null);
    await load().catch((e: Error) => setError((previous) => previous ?? e.message));
    setBusy(false);
  }

  const confirm = () => run(async () => {
    if (!selected || !dossier) throw new Error("Choisissez un créneau.");
    const booked = moving ? await moveAppointment(moving, selected.id) : await bookSlot(dossier.id, selected.id);
    return `${moving ? "Rendez-vous déplacé" : "Rendez-vous demandé"} : ${dayLabel(booked.starts_at)}, ${timeRange(booked)}.`;
  });
  const cancel = (id: string) => run(async () => {
    await cancelAppointment(id, reason);
    return "Rendez-vous annulé. Vous pouvez choisir une nouvelle date quand vous voulez.";
  });

  const startMove = (id: string | null) => { setMoving(id); setSelected(null); setCancelling(null); };
  const startCancel = (id: string) => { setCancelling(id); setMoving(null); setSelected(null); setReason(""); };

  const reference = (applicationId: string) => data?.dossiers.find((d) => d.id === applicationId)?.reference ?? "";
  const list = (items: Appointment[]) => (
    <ul className="conversations">
      {items.map((a) => (
        <li key={a.id}>
          <strong>{dayLabel(a.starts_at)}, {timeRange(a)}</strong> · {appointmentLabel(a.status)}
          <br />
          <span className="muted">Dossier {reference(a.application_id)} · <Place location={a.location} /></span>
          {canCancel(a) && cancelling !== a.id && (
            <div className={styles.actions}>
              {canMove(a)
                ? <button type="button" className="link-inline" disabled={busy} onClick={() => startMove(a.id)}>Changer la date</button>
                : <span className="muted">Date déjà changée deux fois</span>}
              <button type="button" className="link-inline" disabled={busy} onClick={() => startCancel(a.id)}>Annuler le rendez-vous</button>
            </div>
          )}
          {cancelling === a.id && (
            <div className={styles.confirm} role="group" aria-label="Confirmer l'annulation">
              <p>Annuler ce rendez-vous ? Le créneau sera libéré et vous devrez en choisir un autre.</p>
              <label className={styles.choice}>
                Raison (facultatif)
                <input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
              </label>
              <div className={styles.actions}>
                <button type="button" className="btn" disabled={busy} onClick={() => void cancel(a.id)}>
                  {busy ? "Annulation…" : "Oui, annuler"}
                </button>
                <button type="button" className="link" disabled={busy} onClick={() => setCancelling(null)}>Garder le rendez-vous</button>
              </div>
            </div>
          )}
        </li>
      ))}
    </ul>
  );

  const { upcoming, past } = splitAppointments(data?.appointments ?? []);

  return (
    <main className="auth-card orientation">
      <h1>Rendez-vous d&apos;entretien</h1>
      {notice && <p className="notice" role="status">{notice}</p>}
      {error && <p className="error" role="alert">{error}</p>}
      {!data && (error
        ? <button type="button" className="btn" onClick={firstLoad}>Réessayer</button>
        : <p className="muted">Chargement…</p>)}

      {data && (
        <>
          <h2>Mes rendez-vous</h2>
          {upcoming.length ? list(upcoming) : <p className="muted">Aucun rendez-vous à venir.</p>}

          <h2 ref={slotsRef}>{movingAppointment ? "Choisir la nouvelle date" : "Réserver un créneau"}</h2>
          {movingAppointment && (
            <p>
              Rendez-vous actuel : {dayLabel(movingAppointment.starts_at)}, {timeRange(movingAppointment)}. Il reste réservé
              tant que vous n&apos;avez pas confirmé la nouvelle date.{" "}
              <button type="button" className="link-inline" disabled={busy} onClick={() => startMove(null)}>Garder cette date</button>
            </p>
          )}
          {!dossier && (
            <p className="muted">
              {notBookableReason(data.dossiers)}{" "}
              {data.dossiers.length === 0 && <Link href="/preinscription">Commencer une préinscription</Link>}
            </p>
          )}
          {dossier && (
            <>
              {!movingAppointment && bookable.length > 1 ? (
                <label className={styles.choice}>
                  Dossier concerné
                  <select value={dossier.id} onChange={(e) => setDossierId(e.target.value)}>
                    {bookable.map((d) => <option key={d.id} value={d.id}>{d.reference} — {d.program_code}</option>)}
                  </select>
                </label>
              ) : (
                <p className="muted">Dossier {dossier.reference} · {dossier.program_code}</p>
              )}
              {data.slots.length === 0 ? (
                <p>Aucun créneau libre pour le moment. Revenez plus tard.</p>
              ) : (
                <p className="muted">Les heures sont celles de Tunis.</p>
              )}
              {groupByDay(data.slots).map((group) => (
                <section key={group.day}>
                  <h3 className={styles.day}>{group.day}</h3>
                  <ul className={styles.slots}>
                    {group.slots.map((s) => (
                      <li key={s.id}>
                        <button type="button" className={styles.slot} aria-pressed={selected?.id === s.id} disabled={busy}
                          onClick={() => setSelected(s)}>
                          <strong>{timeRange(s)}</strong>
                          <span className="muted">{isLink(s.location) ? "En ligne" : s.location ?? "Lieu non communiqué"}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                </section>
              ))}
              {selected && (
                <div ref={confirmRef} className={styles.confirm} role="group" aria-label="Confirmer le rendez-vous">
                  <p>
                    {movingAppointment ? "Déplacer au" : "Réserver"} <strong>{dayLabel(selected.starts_at)}, {timeRange(selected)}</strong> pour le dossier{" "}
                    {dossier.reference} ?{" "}
                    {movingAppointment
                      ? `Après ce changement, il vous en restera ${Math.max(0, (movingAppointment.reschedules_left ?? 1) - 1)}.`
                      : "Vous pourrez changer la date deux fois, ou annuler, avant le rendez-vous."}
                  </p>
                  <div className={styles.actions}>
                    <button type="button" className="btn" disabled={busy} onClick={() => void confirm()}>
                      {busy ? "Enregistrement…" : movingAppointment ? "Confirmer la nouvelle date" : "Confirmer le rendez-vous"}
                    </button>
                    <button type="button" className="link" disabled={busy} onClick={() => setSelected(null)}>
                      Choisir un autre créneau
                    </button>
                  </div>
                </div>
              )}
            </>
          )}

          {past.length > 0 && <><h2>Passés ou annulés</h2>{list(past)}</>}
        </>
      )}
    </main>
  );
}

function Place({ location }: { location: string | null }) {
  if (isLink(location)) return <a href={location} target="_blank" rel="noopener noreferrer">Lien de la visio</a>;
  return <>{location ?? "lieu non communiqué"}</>;
}
