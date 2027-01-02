"use client";

import { DragEvent, FormEvent, useCallback, useEffect, useRef, useState } from "react";
import RoleGuard from "@/components/RoleGuard";
import {
  chatAvailability,
  DOC_TYPES,
  docTypeLabel,
  EMPTY_UPLOAD,
  fetchDocuments,
  fetchInstitutions,
  fetchPdf,
  fetchRagStatus,
  fetchSyncRuns,
  fileError,
  formatDate,
  indexDocument,
  indexLabel,
  indexTone,
  Institution,
  isIndexing,
  isWebUrl,
  OfficialDocument,
  PAGE_SIZE,
  Publication,
  RagStatus,
  setPublished,
  syncLabel,
  SyncRun,
  titleFromFile,
  uploadDocument,
  UploadForm,
} from "@/lib/documents";
import { pageFor } from "@/lib/navigation";
import styles from "./documents.module.css";

export default function GestionDocumentsPage() {
  return (
    <RoleGuard audience={pageFor("/gestion/documents")!.audience} path="/gestion/documents">
      <GestionDocuments />
    </RoleGuard>
  );
}

/** Dépôt, relecture et publication des PDF officiels (SA-93), état de la base vectorielle (SA-94). */
function GestionDocuments() {
  const [documents, setDocuments] = useState<OfficialDocument[]>();
  const [status, setStatus] = useState<RagStatus>();
  const [runs, setRuns] = useState<SyncRun[]>();
  const [institutions, setInstitutions] = useState<Institution[]>([]);
  const [publication, setPublication] = useState<Publication>("");
  const [page, setPage] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [notice, setNotice] = useState<string>();
  const latest = useRef(0);

  const load = useCallback(async () => {
    const request = ++latest.current; // une réponse en retard ne remplace pas le filtre affiché
    try {
      const [items, rag, journal] = await Promise.all([fetchDocuments(publication, page), fetchRagStatus(), fetchSyncRuns()]);
      if (request !== latest.current) return;
      setDocuments(items);
      setStatus(rag);
      setRuns(journal);
    } catch (e) {
      if (request === latest.current) setError((e as Error).message);
    }
  }, [publication, page]);

  useEffect(() => {
    void load();
  }, [load]);
  useEffect(() => {
    if (!isIndexing(documents)) return;
    const timer = window.setTimeout(() => void load(), 3000);
    return () => window.clearTimeout(timer);
  }, [documents, load]);
  useEffect(() => {
    fetchInstitutions().then(setInstitutions).catch((e: Error) => setError(e.message));
  }, []);

  /** Lance une action, affiche son résultat puis relit la liste et les compteurs. */
  async function run(action: () => Promise<string | void>): Promise<boolean> {
    setBusy(true);
    setError(undefined);
    setNotice(undefined);
    try {
      const message = await action();
      if (message) setNotice(message);
      await load();
      return true;
    } catch (e) {
      setError((e as Error).message);
      return false;
    } finally {
      setBusy(false);
    }
  }

  const upload = (form: UploadForm & { file: File }) =>
    run(async () => {
      await uploadDocument(form);
      // le nouveau document est en tête de la première page
      setPublication("");
      setPage(0);
      return `« ${form.title.trim()} » est déposé, non publié. Relisez-le avant de le publier.`;
    });

  const publish = (d: OfficialDocument) =>
    run(async () => {
      const saved = await setPublished(d.id, !d.is_validated);
      return `« ${saved.title} » est ${saved.is_validated ? "publié" : "retiré"}. ${chatAvailability(saved)}`;
    });

  const index = (d: OfficialDocument) =>
    run(async () => {
      await indexDocument(d.id);
      return `L'indexation de « ${d.title} » est lancée.`;
    });

  async function openPdf(d: OfficialDocument) {
    setError(undefined);
    const tab = window.open("", "_blank"); // ouvert pendant le clic, sinon le navigateur le bloque
    try {
      const url = URL.createObjectURL(await fetchPdf(d.id));
      if (tab) tab.location.href = url;
      else setError("Autorisez les fenêtres de ce site pour lire le PDF.");
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (e) {
      tab?.close();
      setError((e as Error).message);
    }
  }

  const institutionName = (id: number | null) => institutions.find((i) => i.id === id)?.name ?? "non précisé";

  return (
    <main className={`auth-card ${styles.page}`}>
      <h1>Documents officiels</h1>
      <p className="muted">Le chat ne cite que les documents publiés et indexés.</p>
      {notice && <p className="notice" role="status">{notice}</p>}
      {error && (
        <p className="error" role="alert">
          {error} <button type="button" className="link-inline" onClick={() => void run(async () => {})}>Actualiser</button>
        </p>
      )}

      <h2>État de la base vectorielle</h2>
      {status ? <StatusSection status={status} /> : <p className="muted">Chargement…</p>}

      <h2>Déposer un PDF</h2>
      <UploadSection institutions={institutions} busy={busy} onUpload={upload} />

      <h2>Documents</h2>
      <div className={styles.fields}>
        <label>
          Publication
          <select value={publication} onChange={(e) => { setPublication(e.target.value as Publication); setPage(0); }}>
            <option value="">Tous les documents</option>
            <option value="attente">En attente de publication</option>
            <option value="publies">Publiés</option>
          </select>
        </label>
      </div>
      {!documents && !error && <p className="muted">Chargement…</p>}
      {documents?.length === 0 && <p className="muted">Aucun document{page > 0 ? " sur cette page" : ""}.</p>}
      <ul className={styles.list}>
        {documents?.map((d) => (
          <li key={d.id} className={styles.item}>
            <details>
              <summary>
                <span className={styles.title}>{d.title}</span>
                <span className={`${styles.badge} ${d.is_validated ? styles.ok : ""}`}>{d.is_validated ? "Publié" : "Non publié"}</span>
                {d.indexing && (
                  <span className={`${styles.badge} ${styles[indexTone(d.indexing.state)]}`}>{indexLabel(d.indexing.state)}</span>
                )}
              </summary>
              <div className={styles.fiche}>
                <p>{chatAvailability(d)}</p>
                {d.indexing?.error && <p className="error">{d.indexing.error}</p>}
                <dl className="profile">
                  <dt>Type</dt><dd>{docTypeLabel(d.doc_type)}</dd>
                  <dt>Établissement</dt><dd>{institutionName(d.institution_id)}</dd>
                  <dt>Source</dt>
                  <dd>{isWebUrl(d.source_url)
                    ? <a href={d.source_url} target="_blank" rel="noopener noreferrer">{d.source_url}</a>
                    : "déposé par un administrateur"}</dd>
                  <dt>Ajouté le</dt><dd>{formatDate(d.created_at)}</dd>
                  <dt>Modifié le</dt><dd>{formatDate(d.last_changed_at)}</dd>
                  <dt>Passages</dt>
                  <dd>{d.indexing?.chunks ?? 0} indexé(s), dont {d.indexing?.searchable ?? 0} consultable(s) par le chat</dd>
                  <dt>Indexé le</dt><dd>{formatDate(d.indexing?.indexed_at ?? null)}</dd>
                </dl>
                <div className={styles.actions}>
                  {d.has_file && <button type="button" className="btn secondary" onClick={() => void openPdf(d)}>Lire le PDF</button>}
                  {d.has_file && (
                    <button type="button" className="btn secondary" disabled={busy || d.indexing?.state === "en_cours"} onClick={() => void index(d)}>
                      {d.indexing?.chunks ? "Réindexer" : "Indexer"}
                    </button>
                  )}
                  <button type="button" className={d.is_validated ? "btn secondary" : "btn"} disabled={busy} onClick={() => void publish(d)}>
                    {d.is_validated ? "Retirer de la publication" : "Publier"}
                  </button>
                </div>
              </div>
            </details>
          </li>
        ))}
      </ul>
      {(page > 0 || documents?.length === PAGE_SIZE) && (
        <div className={styles.actions}>
          <button type="button" className="btn secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>Précédents</button>
          <span className="muted">Page {page + 1}</span>
          <button type="button" className="btn secondary" disabled={documents?.length !== PAGE_SIZE} onClick={() => setPage(page + 1)}>Suivants</button>
        </div>
      )}

      <h2>Journal des synchronisations</h2>
      {runs?.length === 0 && <p className="muted">Aucune synchronisation enregistrée.</p>}
      {runs && runs.length > 0 && (
        <div className={styles.scroll}>
          <table className="fees">
            <thead><tr><th>Date</th><th>Mode</th><th>Résultat</th><th>Changements</th><th>Erreurs</th></tr></thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.id}>
                  <td>{formatDate(r.started_at)}</td>
                  <td>{r.dry_run ? "Simulation" : "Réelle"}</td>
                  <td>{syncLabel(r.status)}</td>
                  <td>{r.changes.length}</td>
                  <td>
                    {r.errors.length === 0 ? "—" : (
                      <details>
                        <summary>{r.errors.length} erreur(s)</summary>
                        <ul className="reasons">{r.errors.map((message, i) => <li key={i}>{message}</li>)}</ul>
                      </details>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </main>
  );
}

function StatusSection({ status }: { status: RagStatus }) {
  const warnings = [
    status.to_index.total > 0 && `${status.to_index.total} document(s) publié(s) à indexer`,
    status.chunks.other_model > 0 && `${status.chunks.other_model} passage(s) calculé(s) avec un autre modèle, à réindexer`,
    status.documents.unreachable > 0 && `${status.documents.unreachable} document(s) dont la source est inaccessible`,
    status.chunks.orphan > 0 && `${status.chunks.orphan} passage(s) sans document`,
  ].filter(Boolean);
  return (
    <>
      <dl className={styles.tiles}>
        <div className={styles.tile}><dt>Documents publiés</dt><dd>{status.documents.published} / {status.documents.total}</dd></div>
        <div className={styles.tile}><dt>Documents indexés</dt><dd>{status.documents.indexed} / {status.documents.total}</dd></div>
        <div className={styles.tile}><dt>Passages consultables</dt><dd>{status.chunks.searchable} / {status.chunks.total}</dd></div>
        <div className={styles.tile}><dt>Dernière indexation</dt><dd>{formatDate(status.last_indexed_at)}</dd></div>
      </dl>
      {warnings.length > 0 && <p className="notice">À traiter : {warnings.join(" · ")}.</p>}
      <p className="muted">Modèle d&apos;embedding : {status.embedding_model}</p>
    </>
  );
}

function UploadSection({ institutions, busy, onUpload }: {
  institutions: Institution[];
  busy: boolean;
  onUpload: (form: UploadForm & { file: File }) => Promise<boolean>;
}) {
  const [form, setForm] = useState<UploadForm>(EMPTY_UPLOAD);
  const [over, setOver] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  function choose(file: File | undefined) {
    if (!file) return;
    const invalid = fileError(file);
    setProblem(invalid);
    setForm((f) => ({ ...f, file: invalid ? null : file, title: f.title || (invalid ? "" : titleFromFile(file.name)) }));
    if (input.current) input.current.value = ""; // permet de rechoisir le même fichier
  }

  function drop(e: DragEvent) {
    e.preventDefault();
    setOver(false);
    if (!busy) choose(e.dataTransfer.files[0]);
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!form.file) return setProblem("Choisissez un fichier PDF.");
    if (await onUpload({ ...form, file: form.file })) setForm(EMPTY_UPLOAD);
  }

  return (
    <form className={styles.form} onSubmit={submit}>
      <div className={`${styles.drop} ${over ? styles.over : ""}`} onDrop={drop}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}>
        <span>{form.file ? <strong>{form.file.name}</strong> : "Glissez un PDF ici, ou choisissez un fichier (10 Mio au plus)"}</span>
        <input ref={input} type="file" accept="application/pdf,.pdf" aria-label="Fichier PDF" disabled={busy}
          onChange={(e) => choose(e.target.files?.[0])} />
      </div>
      {problem && <p className="error" role="alert">{problem}</p>}
      <div className={styles.fields}>
        <label>
          Titre
          <input required pattern=".*\S.*" maxLength={300} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
        </label>
        <label>
          Type
          <select required value={form.docType} onChange={(e) => setForm({ ...form, docType: e.target.value })}>
            <option value="">Choisir un type</option>
            {Object.entries(DOC_TYPES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <label>
          Établissement (facultatif)
          <select value={form.institutionId} onChange={(e) => setForm({ ...form, institutionId: e.target.value })}>
            <option value="">Non précisé</option>
            {institutions.map((i) => <option key={i.id} value={i.id}>{i.code} — {i.name}</option>)}
          </select>
        </label>
      </div>
      <button type="submit" className="btn" disabled={busy || !form.file}>{busy ? "En cours…" : "Déposer le document"}</button>
    </form>
  );
}
