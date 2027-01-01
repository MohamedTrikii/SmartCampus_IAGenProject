"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import RoleGuard from "@/components/RoleGuard";
import { pageFor } from "@/lib/navigation";
import {
  ANSWER_MAX,
  choiceAnswer,
  dimensionLabel,
  DONT_KNOW,
  Dossier,
  fetchDossiers,
  fetchSession,
  fetchSessions,
  noQuizReason,
  quizDossiers,
  sendAnswer,
  Session,
  sessionFor,
  startSession,
  stepKey,
} from "@/lib/qcm";
import styles from "./qcm.module.css";

export default function QcmPage() {
  return (
    <RoleGuard audience={pageFor("/qcm")!.audience} path="/qcm">
      <Qcm />
    </RoleGuard>
  );
}

/** QCM du candidat (SA-79) : choix du dossier, questions une par une, puis message de fin (la note n'est pas affichée). */
function Qcm() {
  const [dossiers, setDossiers] = useState<Dossier[]>();
  const [sessions, setSessions] = useState<Session[]>([]);
  const [session, setSession] = useState<Session | null>(null);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string>();

  const load = useCallback(async () => {
    setError(undefined);
    try {
      const [mine, active] = await Promise.all([fetchDossiers(), fetchSessions()]);
      setDossiers(mine);
      setSessions(active);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  async function start(dossier: Dossier) {
    setStarting(true);
    setError(undefined);
    try {
      setSession(await startSession(dossier));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setStarting(false);
    }
  }

  if (session?.status === "termine") {
    return (
      <main className="auth-card wide">
        <h1>QCM terminé</h1>
        <p>Vos réponses sont enregistrées. Un responsable de l&apos;établissement les examinera pendant l&apos;entretien.</p>
        <p className="muted">Aucune décision n&apos;est automatique. Prochaine étape : réserver un rendez-vous.</p>
        <Link href="/rendez-vous" className="btn">Choisir un rendez-vous</Link>
      </main>
    );
  }
  if (session?.current_question) return <QuestionStep key={stepKey(session)} session={session} onChange={setSession} />;

  const open = quizDossiers(dossiers ?? []);
  return (
    <main className="auth-card wide">
      <h1>QCM</h1>
      {error && <p className="error" role="alert">{error}</p>}
      {!dossiers && (error
        ? <button type="button" className="btn" onClick={() => void load()}>Réessayer</button>
        : <p className="muted">Chargement…</p>)}
      {dossiers && open.length === 0 && <p className="muted">{noQuizReason(dossiers)}</p>}
      {open.length > 0 && (
        <>
          <p className="muted">
            Quelques questions sur vos connaissances, votre motivation et vos besoins. Chaque réponse est enregistrée :
            vous pouvez quitter la page et reprendre plus tard. Une réponse envoyée ne peut plus être modifiée.
          </p>
          <ul className="conversations">
            {open.map((d) => {
              const active = sessionFor(d, sessions);
              return (
                <li key={d.id}>
                  <p><strong>{d.program_code}</strong> <span className="muted">· dossier {d.reference}</span></p>
                  <button type="button" className="btn" disabled={starting} onClick={() => void start(d)}>
                    {starting ? "Préparation des questions…"
                      : active ? `Reprendre (question ${active.current_index + 1} sur ${active.total_questions})`
                      : "Commencer le QCM"}
                  </button>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </main>
  );
}

function QuestionStep({ session, onChange }: { session: Session; onChange: (s: Session) => void }) {
  const question = session.current_question!;
  const followUp = question.follow_up_count > 0 ? question.follow_up_prompt : null;
  const open = question.options.length === 0;
  const multiple = question.question_type === "choix_multiple";
  const [selected, setSelected] = useState<number[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => heading.current?.focus(), []);

  async function send(answer: string) {
    setBusy(true);
    setError(undefined);
    try {
      onChange((await sendAnswer(session.id, answer)).session);
    } catch (e) {
      // La réponse a pu être enregistrée avant la coupure : on relit l'étape, pour ne jamais répondre à la suivante.
      const message = (e as Error).message;
      try {
        const fresh = await fetchSession(session.id);
        if (stepKey(fresh) !== stepKey(session)) return onChange(fresh);
        setError(`${message} Votre réponse n'a pas été enregistrée : réessayez.`);
      } catch {
        setError(`${message} Rechargez la page pour reprendre où vous en étiez.`);
      }
      setBusy(false);
    }
  }

  const answer = open ? text.trim() : choiceAnswer(question, selected);
  function submit(e: FormEvent) {
    e.preventDefault();
    if (answer && !busy) void send(answer);
  }
  const toggle = (i: number) =>
    setSelected((s) => (!multiple ? [i] : s.includes(i) ? s.filter((x) => x !== i) : [...s, i]));

  const previous = session.answers.find((a) => a.question_index === question.index)?.answer_text;

  return (
    <main className="auth-card wide">
      <p className="muted">
        {session.program_name} · question {session.current_index + 1} sur {session.total_questions} ·{" "}
        {dimensionLabel(question.dimension)}
      </p>
      <progress className={styles.progress} value={session.current_index} max={session.total_questions}
        aria-label="Questions déjà traitées" />
      <h1 ref={heading} tabIndex={-1} className={styles.prompt} dir="auto">{question.prompt}</h1>
      {followUp && (
        <>
          {previous && <p className={styles.previous}><span className="muted">Votre réponse :</span> {previous}</p>}
          <p className="notice">{followUp}</p>
        </>
      )}

      <form className={styles.form} onSubmit={submit}>
        {open ? (
          <textarea rows={6} value={text} maxLength={ANSWER_MAX} dir="auto" disabled={busy}
            aria-label={followUp ? "Complément de réponse" : "Votre réponse"} onChange={(e) => setText(e.target.value)} />
        ) : (
          <fieldset className={styles.options} disabled={busy}>
            <legend className="muted">{multiple ? "Plusieurs réponses possibles" : "Une seule réponse"}</legend>
            {question.options.map((option, i) => (
              <label key={i} className={styles.option}>
                <input type={multiple ? "checkbox" : "radio"} name="option" checked={selected.includes(i)}
                  onChange={() => toggle(i)} />
                <span dir="auto">{option}</span>
              </label>
            ))}
          </fieldset>
        )}
        {error && <p className="error" role="alert">{error}</p>}
        <div className={styles.actions}>
          <button type="submit" className="btn" disabled={busy || !answer}>{busy ? "Envoi…" : "Valider ma réponse"}</button>
          <button type="button" className="link" disabled={busy} onClick={() => void send(DONT_KNOW)}>Je ne sais pas</button>
        </div>
      </form>
    </main>
  );
}
