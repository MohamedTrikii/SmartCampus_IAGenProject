"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "@/lib/api";
import {
  Course,
  durationLabel,
  feesNotes,
  feeStatus,
  fetchCourses,
  fetchProgram,
  formatDecimal,
  groupBySemester,
  levelLabel,
  listHref,
  NOT_PROVIDED,
  officialLink,
  ProgramDetail,
  requirementLines,
} from "@/lib/formations";
import { feeLabel, feePeriod, formatAmount } from "@/lib/orientation";
import styles from "../formations.module.css";

/** Fiche publique d'une formation (SA-86) : conditions, frais et matières tels que renvoyés par l'API. */
export default function FormationPage() {
  const params = useParams<{ code: string }>();
  const code = decodeURIComponent(params.code);
  const [program, setProgram] = useState<ProgramDetail>();
  const [courses, setCourses] = useState<Course[]>();
  const [coursesError, setCoursesError] = useState<string>();
  const [error, setError] = useState<{ message: string; notFound: boolean }>();
  const latest = useRef(0);

  const load = useCallback(async () => {
    const request = ++latest.current; // une réponse en retard ne remplace pas la fiche affichée
    setProgram(undefined);
    setCourses(undefined);
    setError(undefined);
    setCoursesError(undefined);
    const [detail, list] = await Promise.allSettled([fetchProgram(code), fetchCourses(code)]);
    if (request !== latest.current) return;
    if (detail.status === "rejected") {
      const e = detail.reason as Error;
      setError({ message: e.message, notFound: e instanceof ApiError && e.status === 404 });
      return;
    }
    setProgram(detail.value);
    // les matières peuvent manquer sans empêcher de lire la fiche
    if (list.status === "fulfilled") setCourses(list.value);
    else setCoursesError((list.reason as Error).message);
  }, [code]);

  useEffect(() => {
    void load();
  }, [load]);

  if (error) {
    return (
      <main className="auth-card orientation">
        <h1>{error.notFound ? "Formation introuvable" : "Fiche indisponible"}</h1>
        {!error.notFound && <p className="error" role="alert">{error.message}</p>}
        {!error.notFound && <button type="button" className="btn" onClick={() => void load()}>Réessayer</button>}
        <p><Link href={listHref()}>Voir toutes les formations</Link></p>
      </main>
    );
  }
  if (!program) return <main className="auth-card orientation"><p className="muted">Chargement de la fiche…</p></main>;

  const source = officialLink(program.source_url);
  const requirements = program.requirements.map(requirementLines).filter((lines) => lines.length > 0);

  return (
    <main className="auth-card orientation">
      <p><Link href={listHref()}>← Toutes les formations</Link></p>
      <h1>{program.name}</h1>
      <p className="muted">{program.institution.name} · {program.code}</p>

      <dl className="profile">
        <dt>Niveau</dt><dd>{levelLabel(program.level)}</dd>
        {program.specialization && <><dt>Spécialité</dt><dd>{program.specialization}</dd></>}
        <dt>Durée</dt><dd>{durationLabel(program.duration_years)}</dd>
        <dt>Langue</dt><dd>{program.language ?? NOT_PROVIDED}</dd>
      </dl>

      <h2>Présentation</h2>
      {program.description ? <p className={styles.text}>{program.description}</p> : <p className="muted">Non communiquée.</p>}

      <h2>Conditions d&apos;admission</h2>
      {requirements.length === 0 ? (
        <p className="muted">Non communiquées.</p>
      ) : (
        requirements.map((lines, i) => (
          <ul key={i} className="reasons">{lines.map((line) => <li key={line}>{line}</li>)}</ul>
        ))
      )}
      <p className="muted">La décision d&apos;admission est toujours prise par l&apos;établissement.</p>

      <h2>Frais</h2>
      {program.fees.length === 0 ? (
        <p className="muted">Non communiqués.</p>
      ) : (
        <>
          <div className={styles.scroll}>
            <table className="fees">
              <thead><tr><th>Frais</th><th>Année</th><th>Montant</th><th>Statut</th></tr></thead>
              <tbody>
                {program.fees.map((fee) => (
                  <tr key={`${fee.academic_year}-${fee.fee_type}`}>
                    <td>{feeLabel(fee.fee_type)}</td>
                    <td>{fee.academic_year}</td>
                    <td>{formatAmount(fee.amount, fee.currency)}{feePeriod(fee.fee_type)}</td>
                    <td><span className={fee.is_official ? "badge ok" : "badge warn"}>{feeStatus(fee)}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {feesNotes(program.fees).map((note) => <p key={note} className="muted">{note}</p>)}
        </>
      )}

      <h2>Matières</h2>
      {coursesError && <p className="error" role="alert">Matières indisponibles : {coursesError}</p>}
      {courses?.length === 0 && <p className="muted">Non communiquées.</p>}
      {courses && groupBySemester(courses).map((group) => (
        <div key={group.semester ?? "sans-semestre"} className={styles.scroll}>
          <table className="fees">
            <caption className="muted">{group.semester ?? "Semestre non communiqué"}</caption>
            <thead><tr><th>Matière</th><th>Crédits</th><th>Heures</th></tr></thead>
            <tbody>
              {group.courses.map((c) => (
                <tr key={c.id}>
                  <td>{c.name}{!c.is_required && <span className="muted"> (optionnelle)</span>}</td>
                  <td>{c.credits ? formatDecimal(c.credits) : "—"}</td>
                  <td>{c.hours ? formatDecimal(c.hours) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}

      {program.career_outcomes.length > 0 && (
        <><h2>Débouchés</h2><ul className="reasons">{program.career_outcomes.map((o) => <li key={o}>{o}</li>)}</ul></>
      )}
      {program.bridges.length > 0 && (
        <><h2>Passerelles</h2><ul className="reasons">{program.bridges.map((b) => <li key={b}>{b}</li>)}</ul></>
      )}

      <h2>Source officielle</h2>
      {source ? <p><a href={source} target="_blank" rel="noopener noreferrer">Voir la page officielle</a></p>
        : <p className="muted">Non communiquée.</p>}
      {program.last_synced_at && (
        <p className="muted">Dernière mise à jour depuis le site : {new Date(program.last_synced_at).toLocaleDateString("fr-FR")}</p>
      )}

      <div className={styles.actions}>
        <Link href="/orientation" className="btn">Vérifier mon orientation</Link>
        <Link href="/" className="btn secondary">Poser une question</Link>
      </div>
    </main>
  );
}
