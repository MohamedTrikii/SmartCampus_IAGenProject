// Documents officiels (SA-93) et suivi de la base vectorielle (SA-94) : écran réservé à l'administrateur.
// Publier un document est une décision humaine : rien n'est publié automatiquement après un dépôt.
import { api } from "./api";

export type IndexState =
  | "a_jour" | "en_cours" | "erreur" | "jamais_indexe" | "modifie_depuis_indexation" | "autre_modele" | "source_inaccessible";
export type Indexing = { state: IndexState; chunks: number; searchable: number; indexed_at: string | null; error: string | null };
export type OfficialDocument = {
  id: number;
  title: string;
  doc_type: string;
  institution_id: number | null;
  source_url: string | null;
  is_validated: boolean;
  http_status: number | null;
  created_at: string;
  last_fetched_at: string | null;
  last_changed_at: string | null;
  has_file: boolean;
  indexing: Indexing | null;
};
export type RagStatus = {
  embedding_model: string;
  chunks: { total: number; searchable: number; other_model: number; orphan: number };
  documents: { total: number; published: number; indexed: number; unreachable: number };
  last_indexed_at: string | null;
  to_index: { total: number; items: { id: number; title: string; reason: string }[] };
};
export type SyncRun = {
  id: number;
  dry_run: boolean;
  status: string;
  started_at: string;
  finished_at: string | null;
  changes: unknown[];
  errors: string[];
};
export type Institution = { id: number; code: string; name: string };
export type Publication = "" | "attente" | "publies";

export const PAGE_SIZE = 20;
export const MAX_PDF_BYTES = 10 * 1024 * 1024; // même limite que le backend

export const DOC_TYPES: Record<string, string> = {
  brochure: "Brochure",
  reglement: "Règlement",
  faq: "FAQ",
  procedure: "Procédure",
};
export const docTypeLabel = (type: string) => DOC_TYPES[type] ?? type.replaceAll("_", " ");

const INDEX_LABELS: Record<IndexState, string> = {
  a_jour: "Indexé",
  en_cours: "Indexation en cours…",
  erreur: "Erreur d'indexation",
  jamais_indexe: "En attente d'indexation",
  modifie_depuis_indexation: "Modifié, à réindexer",
  autre_modele: "Ancien modèle, à réindexer",
  source_inaccessible: "Erreur : source inaccessible",
};
export const indexLabel = (state: string) => INDEX_LABELS[state as IndexState] ?? state;
export const indexTone = (state: string) =>
  state === "a_jour" ? "ok" : state === "erreur" || state === "source_inaccessible" ? "erreur" : "attente";

const SYNC_LABELS: Record<string, string> = { success: "Succès", partial: "Partiel", failed: "Échec" };
export const syncLabel = (status: string) => SYNC_LABELS[status] ?? status;

/** Ce que le chat peut faire de ce document aujourd'hui. */
export function chatAvailability(document: OfficialDocument): string {
  const index = document.indexing;
  if (index?.state === "source_inaccessible")
    return `Le site a répondu ${document.http_status} à la dernière synchronisation : le chat n'utilise plus ce document.`;
  if (!document.is_validated) return "Non publié : le chat ne l'utilise pas.";
  if (!index || index.searchable === 0) return "Publié, mais aucun passage n'est consultable : le chat ne peut pas encore le citer.";
  if (index.state !== "a_jour") return "Le chat utilise encore l'ancienne indexation de ce document.";
  return "Le chat peut citer ce document.";
}

export type UploadForm = { title: string; docType: string; institutionId: string; file: File | null };
export const EMPTY_UPLOAD: UploadForm = { title: "", docType: "", institutionId: "", file: null };

export function fileError(file: Pick<File, "name" | "size">): string | null {
  if (!/\.pdf$/i.test(file.name)) return "Choisissez un fichier PDF.";
  if (file.size === 0) return "Ce fichier est vide.";
  if (file.size > MAX_PDF_BYTES) return "Le PDF dépasse 10 Mio.";
  return null;
}

/** « reglement-des_etudes.pdf » → « reglement des etudes » : proposition à corriger par la personne. */
export const titleFromFile = (name: string) => name.replace(/\.pdf$/i, "").replace(/[-_]+/g, " ").trim().slice(0, 300);

/** Une date sans fuseau est en UTC, comme côté backend. */
export function formatDate(iso: string | null): string {
  if (!iso) return "—";
  const date = new Date(/(Z|[+-]\d{2}:?\d{2})$/i.test(iso) ? iso : `${iso}Z`);
  return date.toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short", timeZone: "Africa/Tunis" });
}

export const isWebUrl = (url: string | null): url is string => !!url && /^https?:\/\//i.test(url);

export function documentsPath(publication: Publication, page: number): string {
  const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(page * PAGE_SIZE) });
  if (publication) params.set("is_validated", String(publication === "publies"));
  return `/rag/documents?${params}`;
}

export const fetchDocuments = (publication: Publication, page: number) =>
  api.get<OfficialDocument[]>(documentsPath(publication, page));
export const fetchRagStatus = () => api.get<RagStatus>("/rag/status");
export const fetchSyncRuns = () => api.get<SyncRun[]>("/admin/catalog/sync-runs?limit=10");
export const fetchInstitutions = () => api.get<Institution[]>("/institutions");
export const setPublished = (id: number, published: boolean) =>
  api.post<OfficialDocument>(`/rag/documents/${id}/${published ? "publish" : "unpublish"}`);
export const indexDocument = (id: number) => api.post<OfficialDocument>(`/rag/documents/${id}/index`);
/** Une indexation en cours : la liste se relit toute seule jusqu'à la fin. */
export const isIndexing = (documents: OfficialDocument[] | undefined) =>
  !!documents?.some((d) => d.indexing?.state === "en_cours");
export const fetchPdf = (id: number) => api.file(`/rag/documents/${id}/file`);

export function uploadDocument(form: UploadForm & { file: File }) {
  const body = new FormData();
  body.set("file", form.file);
  body.set("title", form.title.trim());
  body.set("doc_type", form.docType);
  if (form.institutionId) body.set("institution_id", form.institutionId);
  return api.upload<{ id: number }>("/rag/documents", body);
}
