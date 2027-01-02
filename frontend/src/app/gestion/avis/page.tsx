"use client";

import { useEffect, useState } from "react";
import RoleGuard from "@/components/RoleGuard";
import type { Feedback } from "@/lib/api";
import { FeedbackReport, fetchFeedback, summary } from "@/lib/feedback";
import { pageFor } from "@/lib/navigation";

export default function GestionAvisPage() {
  return (
    <RoleGuard audience={pageFor("/gestion/avis")!.audience} path="/gestion/avis">
      <GestionAvis />
    </RoleGuard>
  );
}

/** Réponses du chat jugées par les candidats (SA-58) : les 👎 montrent ce qu'il faut corriger. */
function GestionAvis() {
  const [value, setValue] = useState<Feedback>("down");
  const [report, setReport] = useState<FeedbackReport>();
  const [error, setError] = useState<string>();

  useEffect(() => {
    let current = true; // une réponse en retard ne remplace pas le filtre affiché
    setReport(undefined);
    setError(undefined);
    fetchFeedback(value)
      .then((r) => current && setReport(r))
      .catch((e: Error) => current && setError(e.message));
    return () => {
      current = false;
    };
  }, [value]);

  return (
    <main className="auth-card wide">
      <h1>Avis sur les réponses du chat</h1>
      {report && <p>{summary(report)}</p>}
      <p className="muted">
        L&apos;auteur n&apos;est pas affiché ; les emails et les longs numéros sont masqués dans les questions. Une
        question peut encore contenir un nom : ne la partagez pas hors de l&apos;équipe.
      </p>
      <label>
        Afficher{" "}
        <select value={value} onChange={(e) => setValue(e.target.value as Feedback)}>
          <option value="down">les réponses à corriger (👎)</option>
          <option value="up">les réponses utiles (👍)</option>
        </select>
      </label>
      {error && <p className="error">{error}</p>}
      {!report && !error && <p className="muted">Chargement…</p>}
      {report && report.items.length === 0 && <p className="muted">Aucune réponse à afficher.</p>}
      {report && report.items.length > 0 && (
        <ul className="cards feedback-list">
          {report.items.map((i) => (
            <li key={i.message_id}>
              <p dir="auto"><strong>{i.question ?? "Question introuvable"}</strong></p>
              <p dir="auto" className="reply">{i.reply}</p>
              <p className="muted">
                {new Date(i.feedback_at).toLocaleString("fr-FR")}
                {i.model && ` · ${i.model}`}
              </p>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}
