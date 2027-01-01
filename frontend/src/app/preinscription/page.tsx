"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useState } from "react";
import RoleGuard from "@/components/RoleGuard";
import { pageFor } from "@/lib/navigation";
import { BAC_SECTIONS, CURRENT_LEVELS, FIELD_LABELS, ProfileField, savedForm } from "@/lib/orientation";
import {
  AcademicField,
  AcademicForm,
  Application,
  buildAcademic,
  canChangeProgram,
  canSubmit,
  CONSENT_TEXT,
  createDraft,
  EMPTY_ACADEMIC,
  fetchApplications,
  fetchProgramOptions,
  nextStep,
  ProgramOption,
  statusLabel,
  submitApplication,
} from "@/lib/preinscription";
import { useCurrentUser } from "@/lib/useCurrentUser";
import styles from "./preinscription.module.css";

const STEPS = ["Formation", "Mes informations", "Récapitulatif"];

export default function PreinscriptionPage() {
  return (
    <RoleGuard audience={pageFor("/preinscription")!.audience} path="/preinscription">
      <Preinscription />
    </RoleGuard>
  );
}

/** Formulaire en étapes (SA-89). Le brouillon garde la formation ; le reste part à la soumission, avec le consentement. */
function Preinscription() {
  const { user } = useCurrentUser();
  const [applications, setApplications] = useState<Application[]>();
  const [programs, setPrograms] = useState<ProgramOption[]>([]);
  const [current, setCurrent] = useState<Application | null>(null); // dossier en cours de saisie
  const [editing, setEditing] = useState(false);
  const [step, setStep] = useState(0);
  const [programCode, setProgramCode] = useState("");
  const [form, setForm] = useState<AcademicForm>(EMPTY_ACADEMIC);
  const [errors, setErrors] = useState<Partial<Record<ProfileField, string>>>({});
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [notice, setNotice] = useState<string>();

  const load = useCallback(async () => {
    setError(undefined);
    try {
      const [mine, options] = await Promise.all([fetchApplications(), fetchProgramOptions()]);
      setApplications(mine);
      setPrograms(options);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    void load();
    // ce qui a déjà été saisi dans l'orientation (gardé le temps de l'onglet) n'est pas redemandé
    const { current_level, bac_section, bac_year, bac_average } = savedForm.load().form;
    setForm({ current_level, bac_section, bac_year, bac_average });
  }, [load]);

  function open(application: Application | null) {
    setCurrent(application);
    setProgramCode(application?.program_code ?? "");
    setStep(application && !canChangeProgram(application.status) ? 1 : 0);
    setConsent(false);
    setErrors({});
    setError(undefined);
    setNotice(undefined);
    setEditing(true);
  }

  function update(field: AcademicField, value: string) {
    setForm((f) => ({ ...f, [field]: value }));
    setErrors((e) => ({ ...e, [field]: undefined }));
  }

  async function chooseProgram(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    if (!current) {
      setBusy(true);
      try {
        const draft = await createDraft(programCode);
        setCurrent(draft);
        setApplications((list) => [draft, ...(list ?? [])]);
        setNotice(`Brouillon ${draft.reference} enregistré.`);
      } catch (err) {
        setError((err as Error).message);
        return;
      } finally {
        setBusy(false);
      }
    }
    setStep(1);
  }

  function checkAcademic(e: FormEvent) {
    e.preventDefault();
    const built = buildAcademic(form);
    setErrors(built.ok ? {} : built.errors);
    if (built.ok) setStep(2);
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    const built = buildAcademic(form);
    if (!current || !consent || !built.ok) return;
    setBusy(true);
    setError(undefined);
    try {
      const sent = await submitApplication(current, programCode, built.academic);
      setApplications((list) => (list ?? []).map((a) => (a.reference === sent.reference ? sent : a)));
      setEditing(false);
      setNotice(`Préinscription ${sent.reference} soumise. Gardez cette référence pour le suivi.`);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const programName = (code: string | null) => programs.find((p) => p.code === code)?.name ?? code ?? "formation à choisir";
  const hasDraft = applications?.some((a) => a.status === "brouillon");
  const locked = current !== null && !canChangeProgram(current.status);

  const input = (field: AcademicField) => ({
    value: form[field],
    onChange: (e: { target: { value: string } }) => update(field, e.target.value),
    "aria-invalid": errors[field] ? true : undefined,
    "aria-describedby": errors[field] ? `error-${field}` : undefined,
  });
  const fieldError = (field: AcademicField) =>
    errors[field] && <span id={`error-${field}`} className="error">{FIELD_LABELS[field]} : {errors[field]}</span>;

  return (
    <main className="auth-card orientation">
      <h1>Préinscription</h1>
      {notice && <p className="notice" role="status">{notice}</p>}
      {error && <p className="error" role="alert">{error}</p>}
      {!applications && (error
        ? <button type="button" className="btn" onClick={() => void load()}>Réessayer</button>
        : <p className="muted">Chargement…</p>)}

      {applications && !editing && (
        <>
          {applications.length === 0 && (
            <p className="muted">
              Choisissez une formation, complétez vos informations, puis soumettez votre demande. Un responsable de
              l&apos;établissement l&apos;examine : aucune décision n&apos;est automatique.
            </p>
          )}
          <ul className="conversations">
            {applications.map((a) => (
              <li key={a.id}>
                <div className={styles.dossier}>
                  <strong>{programName(a.program_code)}</strong>
                  <span>{statusLabel(a.status)}</span>
                </div>
                <span className="muted">{a.reference} · {nextStep(a.status)}</span>{" "}
                {canSubmit(a.status) && (
                  <button type="button" className="link-inline" onClick={() => open(a)}>
                    {a.status === "brouillon" ? "Continuer" : "Compléter et renvoyer"}
                  </button>
                )}
              </li>
            ))}
          </ul>
          {!hasDraft && (
            <button type="button" className="btn" onClick={() => open(null)}>
              {applications.length ? "Nouvelle préinscription" : "Commencer ma préinscription"}
            </button>
          )}
        </>
      )}

      {applications && editing && (
        <>
          <ol className={styles.steps}>
            {STEPS.map((label, i) => (
              <li key={label} aria-current={i === step ? "step" : undefined}>{i + 1}. {label}</li>
            ))}
          </ol>

          {step === 0 && (
            <form className="orientation-form" onSubmit={chooseProgram}>
              <label>
                Formation choisie
                <select required value={programs.some((p) => p.code === programCode) ? programCode : ""}
                  onChange={(e) => setProgramCode(e.target.value)}>
                  <option value="">Choisir une formation</option>
                  {programs.map((p) => <option key={p.code} value={p.code}>{p.institution.code} — {p.name}</option>)}
                </select>
              </label>
              <p className="muted">
                Vous hésitez ? Consultez les <Link href="/formations">formations</Link> ou l&apos;
                <Link href="/orientation">orientation</Link>. La formation ne peut plus changer après la soumission.
              </p>
              <div className="orientation-actions">
                <button type="submit" className="btn" disabled={busy}>
                  {busy ? "Enregistrement…" : current ? "Continuer" : "Enregistrer le brouillon et continuer"}
                </button>
                <button type="button" className="link" onClick={() => setEditing(false)}>Retour à mes dossiers</button>
              </div>
            </form>
          )}

          {step === 1 && (
            <form className="orientation-form" onSubmit={checkAcademic} noValidate>
              <fieldset>
                <legend>Identité</legend>
                <div>{user?.full_name}<br /><span className="muted">{user?.email} (compte connecté)</span></div>
              </fieldset>
              <fieldset>
                <legend>Parcours et diplôme</legend>
                <label>
                  {FIELD_LABELS.current_level} (obligatoire)
                  <input {...input("current_level")} list="levels" maxLength={50} placeholder="ex. Bac obtenu" />
                  <datalist id="levels">{CURRENT_LEVELS.map((l) => <option key={l} value={l} />)}</datalist>
                  {fieldError("current_level")}
                </label>
                <label>
                  {FIELD_LABELS.bac_section}
                  <input {...input("bac_section")} list="sections" maxLength={100} placeholder="ex. Mathématiques" />
                  <datalist id="sections">{BAC_SECTIONS.map((s) => <option key={s} value={s} />)}</datalist>
                </label>
                <label>
                  {FIELD_LABELS.bac_year}
                  <input {...input("bac_year")} inputMode="numeric" placeholder="ex. 2026" />
                  {fieldError("bac_year")}
                </label>
                <label>
                  {FIELD_LABELS.bac_average} (sur 20)
                  <input {...input("bac_average")} inputMode="decimal" placeholder="ex. 14,5" />
                  {fieldError("bac_average")}
                </label>
              </fieldset>
              <p className="muted">Ces informations ne sont enregistrées qu&apos;à la soumission, avec votre accord.</p>
              <div className="orientation-actions">
                <button type="submit" className="btn">Voir le récapitulatif</button>
                <button type="button" className="link" onClick={() => (locked ? setEditing(false) : setStep(0))}>Retour</button>
              </div>
            </form>
          )}

          {step === 2 && current && (
            <form className="orientation-form" onSubmit={submit}>
              <dl className="profile">
                <dt>Référence</dt><dd>{current.reference}</dd>
                <dt>Formation</dt><dd>{programName(programCode)}</dd>
                <dt>Candidat</dt><dd>{user?.full_name} ({user?.email})</dd>
                {(Object.keys(EMPTY_ACADEMIC) as AcademicField[]).map((f) => (
                  <div key={f} style={{ display: "contents" }}>
                    <dt>{FIELD_LABELS[f]}</dt><dd>{form[f].trim() || "non renseigné"}</dd>
                  </div>
                ))}
              </dl>
              <div className={styles.consent}>
                <input id="consent" type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
                <label htmlFor="consent" style={{ display: "block" }}>{CONSENT_TEXT}</label>
              </div>
              <div className="orientation-actions">
                <button type="submit" className="btn" disabled={busy || !consent}>
                  {busy ? "Envoi…" : "Soumettre ma préinscription"}
                </button>
                <button type="button" className="link" disabled={busy} onClick={() => setStep(1)}>Modifier</button>
              </div>
            </form>
          )}
        </>
      )}
    </main>
  );
}
