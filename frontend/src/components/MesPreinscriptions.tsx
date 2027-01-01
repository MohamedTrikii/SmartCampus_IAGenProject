"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Application, canSubmit, fetchApplications, nextStep, statusLabel } from "@/lib/preinscription";

/** Préinscriptions du candidat et leur statut, dans « Mon espace » (SA-89). */
export default function MesPreinscriptions() {
  const [applications, setApplications] = useState<Application[]>();
  const [error, setError] = useState<string>();

  useEffect(() => {
    fetchApplications()
      .then(setApplications)
      .catch((e: Error) => setError(e.message));
  }, []);

  return (
    <>
      <h2>Mes préinscriptions</h2>
      {error && <p className="error" role="alert">{error}</p>}
      {!applications && !error && <p className="muted">Chargement…</p>}
      {applications?.length === 0 && (
        <p className="muted">Aucune préinscription. <Link href="/preinscription">Commencer une préinscription</Link></p>
      )}
      {applications && applications.length > 0 && (
        <ul className="conversations">
          {applications.map((a) => (
            <li key={a.id}>
              <strong>{a.reference}</strong> · {a.program_code ?? "formation à choisir"} · {statusLabel(a.status)}
              <br />
              <span className="muted">{nextStep(a.status)}</span>
              {canSubmit(a.status) && <> <Link href="/preinscription">Continuer</Link></>}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
