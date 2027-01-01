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
  dayLabel,
  Dossier,
  fetchAppointments,
  fetchDossiers,
  fetchSlots,
  groupByDay,
  isLink,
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
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [notice, setNotice] = useState<string>();
  const confirmRef = useRef<HTMLDivElement>(null);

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

  const bookable = data ? bookableDossiers(data.dossiers, data.appointments) : [];
  const dossier = bookable.find((d) => d.id === dossierId) ?? bookable[0];

  async function confirm() {
    if (!selected || !dossier) return;
    setBusy(true);
    setError(undefined);
    setNotice(undefined);
    try {
      const booked = await bookSlot(dossier.id, selected.id);
      setNotice(`Rendez-vous demandé : ${dayLabel(booked.starts_at)}, ${timeRange(booked)}.`);
    } catch (e) {
      setError((e as Error).message);
    }
    // dans les deux cas l'état a pu changer (créneau pris par quelqu'un d'autre) : on relit tout
    setSelected(null);
    await load().catch((e: Error) => setError((previous) => previous ?? e.message));
    setBusy(false);
  }

  const reference = (applicationId: string) => data?.dossiers.find((d) => d.id === applicationId)?.reference ?? "";
  const list = (items: Appointment[]) => (
    <ul className="conversations">
      {items.map((a) => (
        <li key={a.id}>
          <strong>{dayLabel(a.starts_at)}, {timeRange(a)}</strong> · {appointmentLabel(a.status)}
          <br />
          <span className="muted">Dossier {reference(a.application_id)} · <Place location={a.location} /></span>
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

          <h2>Réserver un créneau</h2>
          {!dossier && (
            <p className="muted">
              {notBookableReason(data.dossiers)}{" "}
              {data.dossiers.length === 0 && <Link href="/preinscription">Commencer une préinscription</Link>}
            </p>
          )}
          {dossier && (
            <>
              {bookable.length > 1 ? (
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
                    Réserver <strong>{dayLabel(selected.starts_at)}, {timeRange(selected)}</strong> pour le dossier{" "}
                    {dossier.reference} ? Le report et l&apos;annulation ne sont pas encore possibles depuis cette page.
                  </p>
                  <div className={styles.actions}>
                    <button type="button" className="btn" disabled={busy} onClick={() => void confirm()}>
                      {busy ? "Réservation…" : "Confirmer le rendez-vous"}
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
