// Préinscription du candidat (SA-89) : brouillon consenti, reprise, justificatifs et suivi.
import { api } from "./api";
import { buildProfile, EMPTY_FORM, ProfileField } from "./orientation";

export type Application = {
  id: string;
  reference: string;
  program_id: number | null;
  program_code: string | null;
  status: string;
};
export type ProgramOption = { code: string; name: string; institution: { code: string; name: string } };
export type ApplicationAttachment = {
  id: number;
  doc_type: "releve_notes" | "diplome" | "identite" | "photo";
  original_name: string;
  mime_type: string | null;
  size_bytes: number | null;
  uploaded_at: string;
};
export type ApplicationDraft = {
  reference: string;
  status: string;
  academic: {
    current_level?: string | null;
    bac_section?: string | null;
    bac_year?: number | string | null;
    bac_average?: number | string | null;
  } | null;
  draft_consent_given_at: string | null;
  draft_consent_text_version: string | null;
  attachments: ApplicationAttachment[];
};

export const ATTACHMENT_TYPES: Record<ApplicationAttachment["doc_type"], string> = {
  releve_notes: "Relevé de notes",
  diplome: "Diplôme",
  identite: "Pièce d'identité",
  photo: "Photo",
};
export const attachmentTypeLabel = (type: string) => (ATTACHMENT_TYPES as Record<string, string>)[type] ?? type;

/** Libellés de docs/acteurs-processus.md et ce que le candidat peut attendre ensuite. */
export const APPLICATION_STATUS: Record<string, { label: string; next: string }> = {
  brouillon: { label: "Brouillon", next: "À compléter et à soumettre." },
  soumise: { label: "Soumise", next: "Un responsable va examiner votre dossier." },
  en_traitement: { label: "En cours de traitement", next: "Un responsable examine votre dossier." },
  complement_demande: { label: "Complément demandé", next: "Vérifiez vos informations puis soumettez à nouveau." },
  en_attente_qcm: { label: "En attente de QCM", next: "Votre dossier est conforme : le QCM est la prochaine étape." },
  qcm_termine: { label: "QCM terminé", next: "La synthèse de votre QCM est en préparation." },
  prete_entretien: { label: "Prête pour entretien", next: "Vous pouvez réserver un rendez-vous." },
  entretien_planifie: { label: "Entretien planifié", next: "Votre rendez-vous est enregistré." },
  acceptee: { label: "Acceptée", next: "L'établissement finalise votre inscription." },
  refusee: { label: "Refusée", next: "Décision prise par un responsable de l'établissement." },
  inscrit: { label: "Inscrit", next: "Votre inscription est finalisée." },
  abandonnee: { label: "Abandonnée", next: "Ce dossier est clos." },
};
export const statusLabel = (status: string) => APPLICATION_STATUS[status]?.label ?? status;
export const nextStep = (status: string) => APPLICATION_STATUS[status]?.next ?? "";

/** Le candidat peut soumettre : un brouillon, ou un dossier dont on a demandé un complément. */
export const canSubmit = (status: string) => status === "brouillon" || status === "complement_demande";
/** La formation se choisit seulement dans le brouillon (409 APPLICATION_PROGRAM_LOCKED ensuite). */
export const canChangeProgram = (status: string) => status === "brouillon";

// TODO : texte rédigé par l'équipe, à faire valider par l'établissement. Changer la version à chaque modification
// du texte, ici et dans routes_applications.py : elle est enregistrée avec le consentement.
export const CONSENT_VERSION = "projet-2027-02";
export const CONSENT_TEXT =
  "J'accepte que mes informations (identité du compte, formation choisie, informations académiques) et les pièces " +
  "que je joins (relevé de notes, diplôme, pièce d'identité, photo) soient enregistrées et consultées par les responsables de l'établissement pour traiter ma demande de préinscription.";

// --- informations académiques -----------------------------------------------------
export type AcademicForm = { current_level: string; bac_section: string; bac_year: string; bac_average: string };
export type AcademicField = keyof AcademicForm;
export const EMPTY_ACADEMIC: AcademicForm = { current_level: "", bac_section: "", bac_year: "", bac_average: "" };
export type Academic = { current_level?: string; bac_section?: string; bac_year?: number; bac_average?: number };
export type AcademicResult =
  | { ok: true; academic: Academic }
  | { ok: false; errors: Partial<Record<ProfileField, string>> };

/** Formulaire d'un dossier repris ; sans information enregistrée, on garde `fallback` (réponses de l'orientation). */
export function restoreAcademic(academic: ApplicationDraft["academic"], fallback: AcademicForm): AcademicForm {
  if (!academic) return fallback;
  return {
    current_level: academic.current_level ?? "",
    bac_section: academic.bac_section ?? "",
    bac_year: academic.bac_year == null ? "" : String(academic.bac_year),
    bac_average: academic.bac_average == null ? "" : String(academic.bac_average),
  };
}

/** Mêmes contrôles que l'orientation (« 14,5 » accepté), avec le niveau actuel obligatoire et 2 décimales au plus. */
export function buildAcademic(form: AcademicForm): AcademicResult {
  const built = buildProfile({ ...EMPTY_FORM, ...form });
  const errors: Partial<Record<ProfileField, string>> = built.ok ? {} : { ...built.errors };
  if (!form.current_level.trim()) errors.current_level = "information obligatoire";
  if (!errors.bac_average && /[.,]\d{3,}$/.test(form.bac_average.trim())) errors.bac_average = "deux décimales au plus";
  if (!built.ok || Object.keys(errors).length) return { ok: false, errors };
  const { current_level, bac_section, bac_year, bac_average } = built.profile;
  return { ok: true, academic: { current_level, bac_section, bac_year, bac_average } };
}

// --- API --------------------------------------------------------------------------
export const fetchProgramOptions = () => api.get<ProgramOption[]>("/programs");
export const fetchApplications = () => api.get<Application[]>("/applications");
export const createDraft = (programCode: string) => api.post<Application>("/applications", { program_code: programCode });
export const fetchApplicationDraft = (application: Application) =>
  api.get<ApplicationDraft>(`/applications/${encodeURIComponent(application.reference)}/draft`);
export const updateApplicationProgram = (application: Application, programCode: string) =>
  api.patch<Application>(`/applications/${encodeURIComponent(application.reference)}/program`, {
    program_code: programCode,
  });
export const saveApplicationDraft = (application: Application, academic: Academic) =>
  api.patch<ApplicationDraft>(`/applications/${encodeURIComponent(application.reference)}/draft`, {
    consent_for_draft: true,
    consent_text_version: CONSENT_VERSION,
    academic,
  });
export const uploadApplicationAttachment = (
  application: Application,
  docType: ApplicationAttachment["doc_type"],
  file: File,
) => {
  const form = new FormData();
  form.append("doc_type", docType);
  form.append("file", file);
  return api.upload<ApplicationDraft>(`/applications/${encodeURIComponent(application.reference)}/attachments`, form);
};
export const deleteApplicationAttachment = (application: Application, attachmentId: number) =>
  api.delete<void>(
    `/applications/${encodeURIComponent(application.reference)}/attachments/${attachmentId}`,
  );
export const downloadApplicationAttachment = (application: Application, attachmentId: number) =>
  api.file(`/applications/${encodeURIComponent(application.reference)}/attachments/${attachmentId}`);

/** Corps de la soumission : la formation n'est envoyée que si elle peut encore changer. */
export function submissionBody(application: Application, programCode: string, academic: Academic) {
  return {
    ...(canChangeProgram(application.status) ? { program_code: programCode } : {}),
    consent: true,
    consent_text_version: CONSENT_VERSION,
    academic,
  };
}
export const submitApplication = (application: Application, programCode: string, academic: Academic) =>
  api.post<Application>(
    `/applications/${encodeURIComponent(application.reference)}/submit`,
    submissionBody(application, programCode, academic),
  );
