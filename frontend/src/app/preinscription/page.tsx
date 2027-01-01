"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import RoleGuard from "@/components/RoleGuard";
import { pageFor } from "@/lib/navigation";
import { BAC_SECTIONS, CURRENT_LEVELS, FIELD_LABELS, ProfileField, savedForm } from "@/lib/orientation";
import {
  AcademicField,
  AcademicForm,
  Application,
  ApplicationAttachment,
  ATTACHMENT_TYPES,
  attachmentTypeLabel,
  buildAcademic,
  canChangeProgram,
  canSubmit,
  CONSENT_TEXT,
  CONSENT_VERSION,
  createDraft,
  deleteApplicationAttachment,
  downloadApplicationAttachment,
  EMPTY_ACADEMIC,
  fetchApplicationDraft,
  fetchApplications,
  fetchProgramOptions,
  nextStep,
  ProgramOption,
  restoreAcademic,
  saveApplicationDraft,
  statusLabel,
  submitApplication,
  updateApplicationProgram,
  uploadApplicationAttachment,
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

/** Ce qui a déjà été saisi dans l'orientation (gardé le temps de l'onglet) n'est pas redemandé. */
function orientationForm(): AcademicForm {
  const { current_level, bac_section, bac_year, bac_average } = savedForm.load().form;
  return { current_level, bac_section, bac_year, bac_average };
}

/** Formulaire SA-89 : sauvegarde serveur après consentement, reprise, justificatifs et soumission. */
function Preinscription() {
  const { user } = useCurrentUser();
  const [applications, setApplications] = useState<Application[]>();
  const [programs, setPrograms] = useState<ProgramOption[]>([]);
  const [current, setCurrent] = useState<Application | null>(null); // dossier en cours de saisie
  const [editing, setEditing] = useState(false);
  const [step, setStep] = useState(0);
  const [programCode, setProgramCode] = useState("");
  const [form, setForm] = useState<AcademicForm>(EMPTY_ACADEMIC);
  const [draftConsent, setDraftConsent] = useState(false);
  const [draftConsentGranted, setDraftConsentGranted] = useState(false);
  const [attachments, setAttachments] = useState<ApplicationAttachment[]>([]);
  const [uploading, setUploading] = useState(false);
  const [savingDraft, setSavingDraft] = useState(false);
  const [errors, setErrors] = useState<Partial<Record<ProfileField, string>>>({});
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [notice, setNotice] = useState<string>();
  const formRef = useRef(form);
  const activeReferenceRef = useRef<string | null>(null);
  const openingRef = useRef(0); // numéro de la dernière ouverture : une réponse plus ancienne est ignorée
  const saveQueueRef = useRef<Promise<boolean>>(Promise.resolve(true));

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
  }, [load]);

  function open(application: Application | null) {
    const opening = ++openingRef.current;
    const initialForm = orientationForm();
    setCurrent(application);
    activeReferenceRef.current = application?.reference ?? null;
    setProgramCode(application?.program_code ?? "");
    setStep(application && !canChangeProgram(application.status) ? 1 : 0);
    setDraftConsent(false);
    setDraftConsentGranted(false);
    setAttachments([]);
    setConsent(false);
    setErrors({});
    setError(undefined);
    setNotice(undefined);
    setEditing(true);
    formRef.current = application ? EMPTY_ACADEMIC : initialForm;
    setForm(formRef.current);
    if (!application) {
      setBusy(false);
      return;
    }

    setBusy(true);
    void fetchApplicationDraft(application)
      .then((draft) => {
        if (openingRef.current !== opening) return;
        const restoredForm = restoreAcademic(draft.academic, initialForm);
        const granted = draft.draft_consent_text_version === CONSENT_VERSION;
        formRef.current = restoredForm;
        setForm(restoredForm);
        setDraftConsentGranted(granted);
        setDraftConsent(granted);
        setAttachments(draft.attachments);
      })
      .catch((e: Error) => {
        if (openingRef.current !== opening) return;
        // un formulaire vide ne doit pas pouvoir écraser les informations déjà enregistrées
        setEditing(false);
        setError(e.message);
      })
      .finally(() => {
        if (openingRef.current === opening) setBusy(false);
      });
  }

  function update(field: AcademicField, value: string) {
    const next = { ...formRef.current, [field]: value };
    formRef.current = next;
    setForm(next);
    setErrors((e) => ({ ...e, [field]: undefined }));
  }

  const persistDraft = useCallback((snapshot: AcademicForm) => {
    if (!current || !(draftConsent || draftConsentGranted)) return Promise.resolve(false);
    const built = buildAcademic(snapshot);
    if (!built.ok) {
      setErrors(built.errors);
      return Promise.resolve(false);
    }

    const pending = saveQueueRef.current.then(async () => {
      setSavingDraft(true);
      try {
        const saved = await saveApplicationDraft(current, built.academic);
        if (activeReferenceRef.current === current.reference) {
          setAttachments(saved.attachments);
          setDraftConsentGranted(true);
          setDraftConsent(true);
          setError(undefined);
        }
        return true;
      } catch (e) {
        if (activeReferenceRef.current === current.reference) setError((e as Error).message);
        return false;
      } finally {
        setSavingDraft(false);
      }
    });
    saveQueueRef.current = pending;
    return pending;
  }, [current, draftConsent, draftConsentGranted]);

  useEffect(() => {
    if (!editing || step !== 1 || !current || !draftConsentGranted) return;
    const timer = window.setTimeout(() => {
      void persistDraft(formRef.current);
    }, 700);
    return () => window.clearTimeout(timer);
  }, [current, draftConsentGranted, editing, form, persistDraft, step]);

  async function chooseProgram(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    if (!current) {
      setBusy(true);
      try {
        const draft = await createDraft(programCode);
        setCurrent(draft);
        activeReferenceRef.current = draft.reference;
        setApplications((list) => [draft, ...(list ?? [])]);
        setNotice(`Brouillon ${draft.reference} enregistré.`);
      } catch (err) {
        setError((err as Error).message);
        return;
      } finally {
        setBusy(false);
      }
    } else if (canChangeProgram(current.status)) {
      setBusy(true);
      try {
        const updated = await updateApplicationProgram(current, programCode);
        setCurrent(updated);
        setApplications((list) => (list ?? []).map((a) => (a.reference === updated.reference ? updated : a)));
      } catch (err) {
        setError((err as Error).message);
        return;
      } finally {
        setBusy(false);
      }
    }
    setStep(1);
  }

  async function checkAcademic(e: FormEvent) {
    e.preventDefault();
    const built = buildAcademic(form);
    setErrors(built.ok ? {} : built.errors);
    if (!built.ok) return;
    if (!draftConsent && !draftConsentGranted) {
      setError("Acceptez la sauvegarde du brouillon pour enregistrer vos informations.");
      return;
    }
    setError(undefined);
    const opening = openingRef.current;
    if (!(await persistDraft(form)) || openingRef.current !== opening) return;
    setStep(2);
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

  async function uploadFile(docType: ApplicationAttachment["doc_type"], file: File | undefined) {
    if (!current || !file) return;
    setUploading(true);
    setError(undefined);
    try {
      const saved = await uploadApplicationAttachment(current, docType, file);
      if (activeReferenceRef.current === current.reference) setAttachments(saved.attachments);
    } catch (e) {
      if (activeReferenceRef.current === current.reference) setError((e as Error).message);
    } finally {
      setUploading(false);
    }
  }

  async function removeAttachment(attachmentId: number) {
    if (!current) return;
    setError(undefined);
    try {
      await deleteApplicationAttachment(current, attachmentId);
      setAttachments((items) => items.filter((item) => item.id !== attachmentId));
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function downloadAttachment(attachment: ApplicationAttachment) {
    if (!current) return;
    setError(undefined);
    try {
      const blob = await downloadApplicationAttachment(current, attachment.id);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = attachment.original_name;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 0);
    } catch (e) {
      setError((e as Error).message);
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
              <fieldset disabled={busy}>
                <legend>Identité</legend>
                <div>{user?.full_name}<br /><span className="muted">{user?.email} (compte connecté)</span></div>
              </fieldset>
              <fieldset disabled={busy}>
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
              <div className={styles.consent}>
                <input
                  id="draft-consent"
                  type="checkbox"
                  checked={draftConsentGranted || draftConsent}
                  disabled={draftConsentGranted}
                  onChange={(e) => setDraftConsent(e.target.checked)}
                />
                <label htmlFor="draft-consent" style={{ display: "block" }}>
                  {CONSENT_TEXT} Le consentement à la soumission sera confirmé séparément à l&apos;étape suivante.
                </label>
              </div>
              {savingDraft && <p className="muted" role="status">Sauvegarde du brouillon…</p>}
              <div className="orientation-actions">
                <button type="submit" className="btn" disabled={busy || savingDraft}>
                  {savingDraft ? "Sauvegarde…" : "Sauvegarder et voir le récapitulatif"}
                </button>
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
              <section aria-labelledby="attachments-title">
                <h2 id="attachments-title">Pièces justificatives</h2>
                <p className="muted">Formats acceptés : PDF, PNG ou JPEG ; 10 Mo maximum par fichier, 10 pièces maximum par dossier.</p>
                {(Object.entries(ATTACHMENT_TYPES) as [ApplicationAttachment["doc_type"], string][]).map(([docType, label]) => (
                  <label key={docType}>
                    {label}
                    <input
                      type="file"
                      accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"
                      disabled={uploading}
                      onChange={(e) => {
                        void uploadFile(docType, e.target.files?.[0]);
                        e.currentTarget.value = "";
                      }}
                    />
                  </label>
                ))}
                {uploading && <p className="muted" role="status">Téléversement…</p>}
                {attachments.length > 0 ? (
                  <ul>
                    {attachments.map((attachment) => (
                      <li key={attachment.id}>
                        {attachmentTypeLabel(attachment.doc_type)} · {attachment.original_name}{" "}
                        <button type="button" className="link-inline" onClick={() => void downloadAttachment(attachment)}>
                          Télécharger
                        </button>{" "}
                        <button
                          type="button"
                          className="link-inline"
                          disabled={uploading}
                          onClick={() => void removeAttachment(attachment.id)}
                        >
                          Retirer
                        </button>
                      </li>
                    ))}
                  </ul>
                ) : <p className="muted">Aucune pièce jointe pour le moment.</p>}
              </section>
              <div className={styles.consent}>
                <input id="consent" type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
                <label htmlFor="consent" style={{ display: "block" }}>{CONSENT_TEXT}</label>
              </div>
              <div className="orientation-actions">
                <button type="submit" className="btn" disabled={busy || uploading || !consent}>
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
