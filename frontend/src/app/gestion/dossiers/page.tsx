"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import RoleGuard from "@/components/RoleGuard";
import { attachmentTypeLabel } from "@/lib/preinscription";
import {
  allowedApplicationTargets,
  allowedEquivalenceTargets,
  ApplicationAttachmentItem,
  ApplicationItem,
  canDecideEquivalenceReport,
  changeApplicationStatus,
  changeEquivalenceStatus,
  CompetencyReportItem,
  decideEquivalenceReport,
  EquivalenceItem,
  EquivalenceReportItem,
  fetchApplicationHistory,
  fetchApplicationAttachments,
  fetchApplications,
  fetchCompetencyReports,
  fetchEquivalenceHistory,
  fetchEquivalenceReports,
  fetchEquivalences,
  fetchPrograms,
  generateEquivalenceReport,
  downloadApplicationAttachmentFile,
  ProgramItem,
  requiresDecisionComment,
  StatusHistoryItem,
} from "@/lib/dossiersAdmin";
import { pageFor } from "@/lib/navigation";
import { useCurrentUser } from "@/lib/useCurrentUser";

type TabKey = "applications" | "equivalences" | "interviews";

const PAGE_SIZE = 50;

const APP_STATUSES = [
  "soumise",
  "en_traitement",
  "complement_demande",
  "en_attente_qcm",
  "qcm_termine",
  "prete_entretien",
  "entretien_planifie",
  "acceptee",
  "refusee",
  "inscrit",
  "abandonnee",
];

const EQ_STATUSES = ["brouillon", "soumise", "en_traitement", "complement_demande", "acceptee", "refusee"];

const STATUS_LABELS: Record<string, string> = {
  brouillon: "Brouillon",
  soumise: "Soumise",
  en_traitement: "En traitement",
  complement_demande: "Complément demandé",
  en_attente_qcm: "En attente QCM",
  qcm_termine: "QCM terminé",
  prete_entretien: "Prête entretien",
  entretien_planifie: "Entretien planifié",
  acceptee: "Acceptée",
  refusee: "Refusée",
  inscrit: "Inscrit",
  abandonnee: "Abandonnée",
  a_examiner: "À examiner",
  valide: "Validé",
  refuse: "Refusé",
};

const ACTION_LABELS: Record<string, string> = {
  en_traitement: "Prendre en traitement",
  complement_demande: "Demander un complément",
  en_attente_qcm: "Valider pour QCM",
  acceptee: "Accepter",
  refusee: "Refuser",
  inscrit: "Finaliser l'inscription",
};

export default function GestionDossiersPage() {
  const { user } = useCurrentUser();

  const [tab, setTab] = useState<TabKey>("applications");
  const [programs, setPrograms] = useState<ProgramItem[]>([]);
  const [filterProgram, setFilterProgram] = useState<string>("");
  const [filterStatus, setFilterStatus] = useState<string>("");
  const [filterUnreliable, setFilterUnreliable] = useState<string>("");

  const [applications, setApplications] = useState<ApplicationItem[]>([]);
  const [selectedAppRef, setSelectedAppRef] = useState<string>("");
  const [appHistory, setAppHistory] = useState<StatusHistoryItem[]>([]);
  const [appAttachments, setAppAttachments] = useState<ApplicationAttachmentItem[]>([]);
  const [downloadingAttachmentId, setDownloadingAttachmentId] = useState<number>();

  const [equivalences, setEquivalences] = useState<EquivalenceItem[]>([]);
  const [selectedEqRef, setSelectedEqRef] = useState<string>("");
  const [eqHistory, setEqHistory] = useState<StatusHistoryItem[]>([]);
  const [eqReports, setEqReports] = useState<EquivalenceReportItem[]>([]);

  const [competencyReports, setCompetencyReports] = useState<CompetencyReportItem[]>([]);
  const [selectedCompId, setSelectedCompId] = useState<string>("");

  const [comment, setComment] = useState<string>("");
  const [finalizeOnReport, setFinalizeOnReport] = useState<boolean>(false);
  const [page, setPage] = useState<number>(0);
  const [busy, setBusy] = useState<boolean>(false);
  const [error, setError] = useState<string>();
  const [notice, setNotice] = useState<string>();

  const canViewEquivalences = Boolean(user && user.role !== "interviewer");

  const loadData = useCallback(async () => {
    if (!user) return;
    setError(undefined);
    const [progs, apps, eqs, comps] = await Promise.all([
      fetchPrograms(),
      fetchApplications({
        status: tab === "applications" ? filterStatus || undefined : undefined,
        program_code: filterProgram || undefined,
        limit: PAGE_SIZE,
        offset: tab === "applications" ? page * PAGE_SIZE : 0,
      }),
      canViewEquivalences
        ? fetchEquivalences({
            status: tab === "equivalences" ? filterStatus || undefined : undefined,
            program_code: filterProgram || undefined,
            limit: PAGE_SIZE,
            offset: tab === "equivalences" ? page * PAGE_SIZE : 0,
          })
        : Promise.resolve([] as EquivalenceItem[]),
      fetchCompetencyReports({
        program_code: filterProgram || undefined,
        has_unreliable: tab === "interviews" ? filterUnreliable || undefined : undefined,
        limit: PAGE_SIZE,
        offset: tab === "interviews" ? page * PAGE_SIZE : 0,
      }),
    ]);
    setPrograms(progs);
    setApplications(apps);
    setEquivalences(eqs);
    setCompetencyReports(comps);
    setSelectedAppRef((prev) => (apps.some((a) => a.reference === prev) ? prev : apps[0]?.reference ?? ""));
    setSelectedEqRef((prev) => (eqs.some((e) => e.reference === prev) ? prev : eqs[0]?.reference ?? ""));
    setSelectedCompId((prev) => (comps.some((c) => c.id === prev) ? prev : comps[0]?.id ?? ""));
  }, [user, canViewEquivalences, tab, filterProgram, filterStatus, filterUnreliable, page]);

  useEffect(() => {
    if (user && !canViewEquivalences && tab === "equivalences") {
      setTab("applications");
      setPage(0);
    }
  }, [user, canViewEquivalences, tab]);

  useEffect(() => {
    setComment("");
    setFinalizeOnReport(false);
  }, [selectedAppRef, selectedEqRef, selectedCompId, tab]);

  useEffect(() => {
    if (!user) return;
    loadData().catch((e: Error) => setError(e.message));
  }, [user, loadData]);

  useEffect(() => {
    if (!user || !selectedAppRef) {
      setAppHistory([]);
      return;
    }
    fetchApplicationHistory(selectedAppRef)
      .then(setAppHistory)
      .catch(() => setAppHistory([]));
  }, [user, selectedAppRef]);

  useEffect(() => {
    setAppAttachments([]);
    if (!user || !selectedAppRef) return;
    fetchApplicationAttachments(selectedAppRef)
      .then(setAppAttachments)
      .catch((e: Error) => setError(e.message));
  }, [user, selectedAppRef]);

  useEffect(() => {
    if (!user || !selectedEqRef) {
      setEqHistory([]);
      setEqReports([]);
      return;
    }
    Promise.all([fetchEquivalenceHistory(selectedEqRef), fetchEquivalenceReports(selectedEqRef)])
      .then(([hist, reps]) => {
        setEqHistory(hist);
        setEqReports(reps);
      })
      .catch(() => {
        setEqHistory([]);
        setEqReports([]);
      });
  }, [user, selectedEqRef]);

  const selectedApp = useMemo(
    () => applications.find((a) => a.reference === selectedAppRef) ?? null,
    [applications, selectedAppRef],
  );

  const selectedEq = useMemo(
    () => equivalences.find((e) => e.reference === selectedEqRef) ?? null,
    [equivalences, selectedEqRef],
  );

  const selectedComp = useMemo(
    () => competencyReports.find((c) => c.id === selectedCompId) ?? null,
    [competencyReports, selectedCompId],
  );

  const linkedCompForApp = useMemo(
    () => (selectedApp ? competencyReports.find((c) => c.application_id === selectedApp.id) ?? null : null),
    [selectedApp, competencyReports],
  );

  const onApplicationDecision = async (targetStatus: string) => {
    if (!selectedApp) return;
    if (requiresDecisionComment(targetStatus) && !comment.trim()) {
      setError("Un commentaire est obligatoire pour refuser un dossier.");
      return;
    }
    setBusy(true);
    setError(undefined);
    setNotice(undefined);
    try {
      await changeApplicationStatus(selectedApp.reference, targetStatus, comment);
      setComment("");
      setFinalizeOnReport(false);
      setNotice(`Dossier ${selectedApp.reference} passé à « ${STATUS_LABELS[targetStatus] ?? targetStatus} ».`);
      await loadData();
      setAppHistory(await fetchApplicationHistory(selectedApp.reference));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Impossible de mettre à jour le statut.");
    } finally {
      setBusy(false);
    }
  };

  const onDownloadApplicationAttachment = async (attachment: ApplicationAttachmentItem) => {
    if (!selectedApp) return;
    setDownloadingAttachmentId(attachment.id);
    setError(undefined);
    try {
      const blob = await downloadApplicationAttachmentFile(selectedApp.reference, attachment.id);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = attachment.original_name;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 0);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Impossible de télécharger la pièce.");
    } finally {
      setDownloadingAttachmentId(undefined);
    }
  };

  const onEquivalenceDecision = async (targetStatus: string) => {
    if (!selectedEq) return;
    if (requiresDecisionComment(targetStatus) && !comment.trim()) {
      setError("Un commentaire est obligatoire pour refuser une demande d'équivalence.");
      return;
    }
    setBusy(true);
    setError(undefined);
    setNotice(undefined);
    try {
      await changeEquivalenceStatus(selectedEq.reference, targetStatus, comment);
      setComment("");
      setFinalizeOnReport(false);
      setNotice(`Équivalence ${selectedEq.reference} passée à « ${STATUS_LABELS[targetStatus] ?? targetStatus} ».`);
      await loadData();
      setEqHistory(await fetchEquivalenceHistory(selectedEq.reference));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Impossible de modifier le statut de l'équivalence.");
    } finally {
      setBusy(false);
    }
  };

  const onGenerateEqReport = async () => {
    if (!selectedEq) return;
    setBusy(true);
    setError(undefined);
    setNotice(undefined);
    try {
      await generateEquivalenceReport(selectedEq.reference);
      setEqReports(await fetchEquivalenceReports(selectedEq.reference));
      setNotice(`Rapport de pré-analyse généré pour ${selectedEq.reference}.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Impossible de générer le rapport d'équivalence.");
    } finally {
      setBusy(false);
    }
  };

  const onDecideEqReport = async (reportId: string, status: "valide" | "refuse") => {
    if (!selectedEq) return;
    if (requiresDecisionComment(status) && !comment.trim()) {
      setError("Un commentaire est obligatoire pour refuser un rapport d'équivalence.");
      return;
    }
    setBusy(true);
    setError(undefined);
    setNotice(undefined);
    try {
      await decideEquivalenceReport(selectedEq.reference, reportId, status, comment, finalizeOnReport);
      setComment("");
      setFinalizeOnReport(false);
      setNotice(`Rapport d'équivalence marqué « ${STATUS_LABELS[status]} ».`);
      await loadData();
      const [hist, reps] = await Promise.all([
        fetchEquivalenceHistory(selectedEq.reference),
        fetchEquivalenceReports(selectedEq.reference),
      ]);
      setEqHistory(hist);
      setEqReports(reps);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur lors de la décision sur le rapport.");
    } finally {
      setBusy(false);
    }
  };

  const onTabChange = (next: TabKey) => {
    setTab(next);
    setFilterStatus("");
    setPage(0);
    setComment("");
    setFinalizeOnReport(false);
    setError(undefined);
    setNotice(undefined);
  };

  const renderPagination = (count: number) => {
    if (page === 0 && count < PAGE_SIZE) return null;
    return (
      <div className="courses-actions" style={{ marginTop: "0.75rem" }}>
        {count === PAGE_SIZE && (
          <p className="muted" style={{ margin: 0 }}>
            Affichage limité à {PAGE_SIZE} éléments par page — utilisez la pagination ou affinez les filtres.
          </p>
        )}
        <div className="courses-actions">
          <button
            type="button"
            className="btn-secondary"
            disabled={page === 0 || busy}
            onClick={() => setPage((p) => Math.max(0, p - 1))}
          >
            Précédent
          </button>
          <span className="muted">Page {page + 1}</span>
          <button
            type="button"
            className="btn-secondary"
            disabled={count < PAGE_SIZE || busy}
            onClick={() => setPage((p) => p + 1)}
          >
            Suivant
          </button>
        </div>
      </div>
    );
  };

  return (
    <RoleGuard audience={pageFor("/gestion/dossiers")!.audience} path="/gestion/dossiers">
      <main className="admin-shell">
        <section className="panel-card">
          <div className="panel-head">
            <div>
              <h1>Suivi des dossiers des candidats</h1>
              <p className="muted">
                Préinscriptions, demandes d&apos;équivalence et rapports d&apos;entretien par compétences. Toute
                décision officielle est prise par un responsable humain.
              </p>
            </div>
            <button className="btn-secondary" onClick={() => void loadData()}>
              Actualiser
            </button>
          </div>

          <div className="tabs-row">
            <button
              type="button"
              className={`tab-btn ${tab === "applications" ? "active" : ""}`}
              onClick={() => onTabChange("applications")}
            >
              Préinscriptions ({applications.length})
            </button>
            {canViewEquivalences && (
              <button
                type="button"
                className={`tab-btn ${tab === "equivalences" ? "active" : ""}`}
                onClick={() => onTabChange("equivalences")}
              >
                Équivalences ({equivalences.length})
              </button>
            )}
            <button
              type="button"
              className={`tab-btn ${tab === "interviews" ? "active" : ""}`}
              onClick={() => onTabChange("interviews")}
            >
              Entretiens &amp; Compétences ({competencyReports.length})
            </button>
          </div>

          <div className="filters-row">
            <label>
              Formation
              <select
                value={filterProgram}
                onChange={(e) => {
                  setFilterProgram(e.target.value);
                  setPage(0);
                }}
              >
                <option value="">Toutes</option>
                {programs.map((p) => (
                  <option key={p.code} value={p.code}>
                    {p.code} — {p.name}
                  </option>
                ))}
              </select>
            </label>

            {tab !== "interviews" ? (
              <label>
                Statut
                <select
                  value={filterStatus}
                  onChange={(e) => {
                    setFilterStatus(e.target.value);
                    setPage(0);
                  }}
                >
                  <option value="">Tous</option>
                  {(tab === "applications" ? APP_STATUSES : EQ_STATUSES).map((s) => (
                    <option key={s} value={s}>
                      {STATUS_LABELS[s] ?? s}
                    </option>
                  ))}
                </select>
              </label>
            ) : (
              <label>
                Fiabilité des réponses
                <select
                  value={filterUnreliable}
                  onChange={(e) => {
                    setFilterUnreliable(e.target.value);
                    setPage(0);
                  }}
                >
                  <option value="">Toutes</option>
                  <option value="true">Avec réponses non fiables</option>
                  <option value="false">Toutes évaluables</option>
                </select>
              </label>
            )}
          </div>

          {error && <p className="error">{error}</p>}
          {notice && <p className="notice">{notice}</p>}
        </section>

        {tab === "applications" && (
          <section className="panel-card">
            <div className="catalog-split">
              <div className="program-list">
                {applications.length === 0 ? (
                  <p className="muted">Aucune préinscription pour ces filtres.</p>
                ) : (
                  applications.map((app) => (
                    <button
                      key={app.reference}
                      type="button"
                      className={`program-item ${selectedAppRef === app.reference ? "active" : ""}`}
                      onClick={() => setSelectedAppRef(app.reference)}
                    >
                      <div className="program-item-top">
                        <span className="code">{app.reference}</span>
                        <span className="badge">{STATUS_LABELS[app.status] ?? app.status}</span>
                        {app.program_code && <span className="badge neutral">{app.program_code}</span>}
                      </div>
                      <div className="program-item-name">{app.candidate_name ?? app.candidate_email ?? "Candidat"}</div>
                    </button>
                  ))
                )}
                {renderPagination(applications.length)}
              </div>

              <div className="program-detail">
                {!selectedApp ? (
                  <p className="muted">Sélectionnez un dossier de préinscription.</p>
                ) : (
                  <>
                    <div className="detail-header">
                      <div>
                        <h3>
                          {selectedApp.reference} — {selectedApp.candidate_name ?? "Candidat"}
                        </h3>
                        <p className="muted">
                          {selectedApp.candidate_email ?? ""}
                          {selectedApp.program_code ? ` · ${selectedApp.program_code} (${selectedApp.program_name})` : ""}
                        </p>
                      </div>
                      <span className="badge">{STATUS_LABELS[selectedApp.status] ?? selectedApp.status}</span>
                    </div>

                    {selectedApp.reviewer_comment && (
                      <p className="description-box">Dernier commentaire : {selectedApp.reviewer_comment}</p>
                    )}

                    <div className="course-editor">
                      <h4>Pièces justificatives</h4>
                      {appAttachments.length === 0 ? (
                        <p className="muted">Aucune pièce justificative déposée.</p>
                      ) : (
                        <ul>
                          {appAttachments.map((attachment) => (
                            <li key={attachment.id}>
                              {attachmentTypeLabel(attachment.doc_type)} · {attachment.original_name}{" "}
                              <button
                                type="button"
                                className="link-inline"
                                disabled={downloadingAttachmentId === attachment.id}
                                onClick={() => void onDownloadApplicationAttachment(attachment)}
                              >
                                {downloadingAttachmentId === attachment.id ? "Téléchargement…" : "Télécharger"}
                              </button>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>

                    {linkedCompForApp && (
                      <div className="course-editor">
                        <h4>Rapport de compétences lié</h4>
                        <p className="muted">
                          Niveau : <strong>{linkedCompForApp.level_assessment}</strong> · Score :{" "}
                          {linkedCompForApp.total_score}/{linkedCompForApp.max_score} ({linkedCompForApp.percentage} %)
                        </p>
                        <p>{linkedCompForApp.summary_for_teacher}</p>
                      </div>
                    )}

                    {allowedApplicationTargets(user?.role, selectedApp.status).length > 0 && (
                      <div className="course-editor">
                        <h4>Décision du responsable</h4>
                        <textarea
                          rows={2}
                          placeholder="Commentaire (obligatoire en cas de refus)"
                          value={comment}
                          onChange={(e) => setComment(e.target.value)}
                        />
                        <div className="courses-actions">
                          {allowedApplicationTargets(user?.role, selectedApp.status).map((target) => (
                            <button
                              key={target}
                              type="button"
                              className={target === "refusee" ? "btn-secondary" : "btn"}
                              disabled={busy}
                              onClick={() => void onApplicationDecision(target)}
                            >
                              {ACTION_LABELS[target] ?? target}
                            </button>
                          ))}
                        </div>
                      </div>
                    )}

                    <h4>Historique des statuts</h4>
                    {appHistory.length === 0 ? (
                      <p className="muted">Aucune transition enregistrée.</p>
                    ) : (
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Date</th>
                            <th>Transition</th>
                            <th>Acteur</th>
                            <th>Commentaire</th>
                          </tr>
                        </thead>
                        <tbody>
                          {appHistory.map((h) => (
                            <tr key={h.id}>
                              <td>{new Date(h.changed_at).toLocaleString("fr-FR")}</td>
                              <td>
                                {h.old_status ?? "—"} → {h.new_status}
                              </td>
                              <td>{h.actor_label}</td>
                              <td>{h.comment ?? "—"}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    )}
                  </>
                )}
              </div>
            </div>
          </section>
        )}

        {tab === "equivalences" && canViewEquivalences && (
          <section className="panel-card">
            <div className="catalog-split">
              <div className="program-list">
                {equivalences.length === 0 ? (
                  <p className="muted">Aucune demande d&apos;équivalence pour ces filtres.</p>
                ) : (
                  equivalences.map((eq) => (
                    <button
                      key={eq.reference}
                      type="button"
                      className={`program-item ${selectedEqRef === eq.reference ? "active" : ""}`}
                      onClick={() => setSelectedEqRef(eq.reference)}
                    >
                      <div className="program-item-top">
                        <span className="code">{eq.reference}</span>
                        <span className="badge">{STATUS_LABELS[eq.status] ?? eq.status}</span>
                      </div>
                      <div className="program-item-name">
                        {eq.previous_diploma} — {eq.previous_institution}
                      </div>
                    </button>
                  ))
                )}
                {renderPagination(equivalences.length)}
              </div>

              <div className="program-detail">
                {!selectedEq ? (
                  <p className="muted">Sélectionnez un dossier d&apos;équivalence.</p>
                ) : (
                  <>
                    <div className="detail-header">
                      <div>
                        <h3>
                          {selectedEq.reference} — {selectedEq.previous_diploma}
                        </h3>
                        <p className="muted">Établissement d&apos;origine : {selectedEq.previous_institution}</p>
                      </div>
                      <span className="badge">{STATUS_LABELS[selectedEq.status] ?? selectedEq.status}</span>
                    </div>

                    {selectedEq.academic_path && <p className="description-box">{selectedEq.academic_path}</p>}

                    <h4>Matières suivies ({selectedEq.courses.length})</h4>
                    {selectedEq.courses.length === 0 ? (
                      <p className="muted">Aucune matière enregistrée.</p>
                    ) : (
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Matière</th>
                            <th>Note</th>
                            <th>Crédits</th>
                            <th>Heures</th>
                          </tr>
                        </thead>
                        <tbody>
                          {selectedEq.courses.map((c) => (
                            <tr key={c.id}>
                              <td>{c.name}</td>
                              <td>{c.grade ? `${c.grade}/${c.max_grade ?? "20"}` : "—"}</td>
                              <td>{c.credits ?? "—"}</td>
                              <td>{c.hours ?? "—"}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    )}

                    <div className="courses-header">
                      <h4>Rapports de pré-analyse d&apos;équivalence ({eqReports.length})</h4>
                      {user?.role !== "direction" &&
                        user?.role !== "interviewer" &&
                        selectedEq.status !== "acceptee" &&
                        selectedEq.status !== "refusee" && (
                          <button type="button" className="btn-secondary" disabled={busy} onClick={() => void onGenerateEqReport()}>
                            Générer un rapport
                          </button>
                        )}
                    </div>

                    {eqReports.length === 0 ? (
                      <p className="muted">Aucun rapport de pré-analyse généré.</p>
                    ) : (
                      eqReports.map((rep) => (
                        <div key={rep.id} className="course-editor">
                          <div className="detail-header">
                            <strong>
                              Taux indicatif : {rep.indicative_rate} % ({rep.analysis_source})
                            </strong>
                            <span className="badge">{STATUS_LABELS[rep.status] ?? rep.status}</span>
                          </div>
                          <p>{rep.summary}</p>
                          <p className="muted">{rep.disclaimer}</p>
                          {rep.missing_courses.length > 0 && (
                            <p className="muted">
                              Matières manquantes : {rep.missing_courses.map((m) => m.target_course_name).join(", ")}
                            </p>
                          )}
                          {canDecideEquivalenceReport(user?.role, rep.status) && (
                            <>
                              <textarea
                                rows={2}
                                placeholder="Commentaire de décision (obligatoire pour refuser)"
                                value={comment}
                                onChange={(e) => setComment(e.target.value)}
                              />
                              <label className="checkbox-inline">
                                <input
                                  type="checkbox"
                                  checked={finalizeOnReport}
                                  onChange={(e) => setFinalizeOnReport(e.target.checked)}
                                />
                                Finaliser également le dossier d&apos;équivalence
                              </label>
                              <div className="courses-actions">
                                <button
                                  type="button"
                                  className="btn"
                                  disabled={busy}
                                  onClick={() => void onDecideEqReport(rep.id, "valide")}
                                >
                                  Valider le rapport
                                </button>
                                <button
                                  type="button"
                                  className="btn-secondary"
                                  disabled={busy}
                                  onClick={() => void onDecideEqReport(rep.id, "refuse")}
                                >
                                  Refuser le rapport
                                </button>
                              </div>
                            </>
                          )}
                        </div>
                      ))
                    )}

                    {allowedEquivalenceTargets(user?.role, selectedEq.status).length > 0 && (
                      <div className="course-editor">
                        <h4>Décision sur le dossier d&apos;équivalence</h4>
                        <textarea
                          rows={2}
                          placeholder="Commentaire (obligatoire en cas de refus)"
                          value={comment}
                          onChange={(e) => setComment(e.target.value)}
                        />
                        <div className="courses-actions">
                          {allowedEquivalenceTargets(user?.role, selectedEq.status).map((target) => (
                            <button
                              key={target}
                              type="button"
                              className={target === "refusee" ? "btn-secondary" : "btn"}
                              disabled={busy}
                              onClick={() => void onEquivalenceDecision(target)}
                            >
                              {ACTION_LABELS[target] ?? target}
                            </button>
                          ))}
                        </div>
                      </div>
                    )}

                    <h4>Historique d&apos;audit</h4>
                    {eqHistory.length === 0 ? (
                      <p className="muted">Aucune transition enregistrée.</p>
                    ) : (
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Date</th>
                            <th>Type</th>
                            <th>Transition</th>
                            <th>Acteur</th>
                            <th>Commentaire</th>
                          </tr>
                        </thead>
                        <tbody>
                          {eqHistory.map((h) => (
                            <tr key={h.id}>
                              <td>{new Date(h.changed_at).toLocaleString("fr-FR")}</td>
                              <td>{h.entity_type}</td>
                              <td>
                                {h.old_status ?? "—"} → {h.new_status}
                              </td>
                              <td>{h.actor_label}</td>
                              <td>{h.comment ?? "—"}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    )}
                  </>
                )}
              </div>
            </div>
          </section>
        )}

        {tab === "interviews" && (
          <section className="panel-card">
            <div className="catalog-split">
              <div className="program-list">
                {competencyReports.length === 0 ? (
                  <p className="muted">Aucun rapport de compétences disponible.</p>
                ) : (
                  competencyReports.map((rep) => (
                    <button
                      key={rep.id}
                      type="button"
                      className={`program-item ${selectedCompId === rep.id ? "active" : ""}`}
                      onClick={() => setSelectedCompId(rep.id)}
                    >
                      <div className="program-item-top">
                        <span className="badge">{rep.program_code}</span>
                        <span className="badge neutral">{rep.level_assessment}</span>
                        {rep.unreliable_count > 0 && (
                          <span className="badge warn">{rep.unreliable_count} non fiable(s)</span>
                        )}
                      </div>
                      <div className="program-item-name">
                        {rep.program_name} · {rep.total_score}/{rep.max_score} ({rep.percentage} %)
                      </div>
                    </button>
                  ))
                )}
                {renderPagination(competencyReports.length)}
              </div>

              <div className="program-detail">
                {!selectedComp ? (
                  <p className="muted">Sélectionnez un rapport de compétences.</p>
                ) : (
                  <>
                    <div className="detail-header">
                      <div>
                        <h3>
                          {selectedComp.program_code} — {selectedComp.program_name}
                        </h3>
                        <p className="muted">
                          Score : {selectedComp.total_score}/{selectedComp.max_score} ({selectedComp.percentage} %) ·
                          Source : {selectedComp.evaluation_source}
                        </p>
                      </div>
                      <span className="badge">{selectedComp.level_assessment}</span>
                    </div>

                    <p className="description-box">{selectedComp.summary_for_teacher}</p>
                    <p className="muted">{selectedComp.disclaimer}</p>

                    {selectedComp.strengths.length > 0 && (
                      <p>
                        <strong>Points forts :</strong> {selectedComp.strengths.join(" · ")}
                      </p>
                    )}
                    {selectedComp.difficulties.length > 0 && (
                      <p>
                        <strong>Difficultés / alertes :</strong> {selectedComp.difficulties.join(" · ")}
                      </p>
                    )}

                    <h4>Détail par question</h4>
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>#</th>
                          <th>Dimension</th>
                          <th>Réponse</th>
                          <th>Note</th>
                          <th>Fiabilité</th>
                        </tr>
                      </thead>
                      <tbody>
                        {selectedComp.question_evaluations.map((q) => (
                          <tr key={q.question_index}>
                            <td>Q{q.question_index + 1}</td>
                            <td>{q.dimension}</td>
                            <td>{q.candidate_answer || "—"}</td>
                            <td>{q.score !== null ? `${q.score}/${q.max_score}` : "—"}</td>
                            <td>
                              {q.unreliable ? (
                                <span className="badge warn">Non fiable : {q.unreliable_reason}</span>
                              ) : (
                                <span className="badge ok">Fiable</span>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </>
                )}
              </div>
            </div>
          </section>
        )}
      </main>
    </RoleGuard>
  );
}
