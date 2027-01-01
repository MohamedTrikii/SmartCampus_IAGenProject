"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import RoleGuard from "@/components/RoleGuard";
import {
  CatalogSource,
  getProgram,
  Institution,
  listCatalogSources,
  listCatalogSyncRuns,
  listInstitutions,
  listProgramCourses,
  listPrograms,
  ProgramDetail,
  ProgramSummary,
  replaceProgramCourses,
  SyncRun,
  triggerCatalogSync,
} from "@/lib/api";
import {
  buildProgramCoursesPayload,
  canAccessCatalogAdmin,
  canEditProgramCourses,
  canTriggerSync,
  CourseDraft,
  emptyCourseDraft,
  toCourseDraft,
} from "@/lib/catalogAdmin";
import { pageFor } from "@/lib/navigation";
import { useCurrentUser } from "@/lib/useCurrentUser";

const LEVEL_LABELS: Record<string, string> = {
  licence: "Licence",
  prepa: "Prépa",
  ingenieur: "Ingénieur",
  master: "Master",
  autre: "Autre",
};

const STATUS_LABELS: Record<string, string> = {
  running: "En cours",
  success: "Succès",
  partial: "Partiel",
  failed: "Échec",
};

const SYNC_POLL_INTERVAL_MS = 3000;
const SYNC_POLL_TIMEOUT_MS = 120_000;

export default function GestionCataloguePage() {
  const { user } = useCurrentUser();

  const [institutions, setInstitutions] = useState<Institution[]>([]);
  const [sources, setSources] = useState<CatalogSource[]>([]);
  const [syncRuns, setSyncRuns] = useState<SyncRun[]>([]);
  const [programs, setPrograms] = useState<ProgramSummary[]>([]);
  const [selectedCode, setSelectedCode] = useState<string>("");
  const [programDetail, setProgramDetail] = useState<ProgramDetail | null>(null);
  const [courseDrafts, setCourseDrafts] = useState<CourseDraft[]>([]);

  const [filterInstitution, setFilterInstitution] = useState<string>("");
  const [filterLevel, setFilterLevel] = useState<string>("");
  const [selectedSites, setSelectedSites] = useState<string[]>([]);
  const [hasSimulated, setHasSimulated] = useState(false);

  const [syncing, setSyncing] = useState(false);
  const [pendingSync, setPendingSync] = useState<{ baselineId: number; dryRun: boolean; deadline: number } | null>(
    null,
  );
  const [savingCourses, setSavingCourses] = useState(false);
  const [dirtyCourses, setDirtyCourses] = useState(false);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [error, setError] = useState<string>();
  const [notice, setNotice] = useState<string>();

  const allowed = canAccessCatalogAdmin(user?.role);

  const loadPrograms = useCallback(async () => {
    const items = await listPrograms({
      institution: filterInstitution || undefined,
      level: filterLevel || undefined,
    });
    setPrograms(items);
    setSelectedCode((prev) => (items.some((p) => p.code === prev) ? prev : items[0]?.code ?? ""));
  }, [filterInstitution, filterLevel]);

  const loadAdminData = useCallback(async () => {
    const [insts, srcs, runs] = await Promise.all([
      listInstitutions(),
      listCatalogSources(),
      listCatalogSyncRuns(20),
    ]);
    setInstitutions(insts);
    setSources(srcs);
    setSyncRuns(runs);
  }, []);

  useEffect(() => {
    if (!user || !allowed) return;
    setError(undefined);
    Promise.all([loadAdminData(), loadPrograms()]).catch((e: Error) => setError(e.message));
  }, [user, allowed, loadAdminData, loadPrograms]);

  const loadProgramDetail = useCallback(async (code: string) => {
    if (!code) {
      setProgramDetail(null);
      setCourseDrafts([]);
      setDirtyCourses(false);
      return;
    }
    setLoadingDetail(true);
    try {
      const [detail, courses] = await Promise.all([getProgram(code), listProgramCourses(code)]);
      setProgramDetail(detail);
      setCourseDrafts(courses.map(toCourseDraft));
      setDirtyCourses(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Impossible de charger la formation.");
    } finally {
      setLoadingDetail(false);
    }
  }, []);

  useEffect(() => {
    if (user && allowed && selectedCode) {
      void loadProgramDetail(selectedCode);
    } else if (!selectedCode) {
      setProgramDetail(null);
      setCourseDrafts([]);
      setDirtyCourses(false);
    }
  }, [user, allowed, selectedCode, loadProgramDetail]);

  const hasRunningSync = useMemo(() => syncRuns.some((r) => r.status === "running"), [syncRuns]);

  useEffect(() => {
    if (!user || !allowed || (!hasRunningSync && !pendingSync)) return;
    const timer = window.setInterval(() => {
      if (pendingSync && Date.now() >= pendingSync.deadline) {
        setPendingSync(null);
        setNotice(
          "Délai d'attente dépassé pour le résultat de la synchronisation : actualisez le journal dans quelques instants.",
        );
        return;
      }
      void listCatalogSyncRuns(20)
        .then((runs) => {
          setSyncRuns(runs);
          if (pendingSync) {
            const newRun = runs.find((r) => r.id > pendingSync.baselineId);
            if (newRun && newRun.status !== "running") {
              const wasDryRun = pendingSync.dryRun;
              setPendingSync(null);
              setNotice(
                `Synchronisation ${wasDryRun ? "(simulation) " : ""}terminée : ${STATUS_LABELS[newRun.status] ?? newRun.status}.`,
              );
              if (!wasDryRun) {
                void loadPrograms();
                if (selectedCode) void loadProgramDetail(selectedCode);
              }
            }
          } else if (!runs.some((r) => r.status === "running")) {
            void loadPrograms();
            if (selectedCode) void loadProgramDetail(selectedCode);
          }
        })
        .catch(() => {});
    }, SYNC_POLL_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [user, allowed, hasRunningSync, pendingSync, loadPrograms, loadProgramDetail, selectedCode]);

  const toggleSite = (code: string) => {
    setSelectedSites((prev) => (prev.includes(code) ? prev.filter((c) => c !== code) : [...prev, code]));
  };

  const onTriggerSync = async (dryRun: boolean) => {
    if (!dryRun) {
      const warnings = [
        "Lancer une synchronisation réelle mettra à jour le catalogue en base à partir des sites officiels.",
      ];
      if (!hasSimulated) {
        warnings.push("Aucune simulation (dry-run) n'a encore été effectuée.");
      }
      if (dirtyCourses) {
        warnings.push("Attention : des modifications non enregistrées sur les matières seront perdues.");
      }
      warnings.push("Voulez-vous continuer ?");
      if (!window.confirm(warnings.join("\n\n"))) return;
    }

    setError(undefined);
    setNotice(undefined);
    setSyncing(true);
    const baselineId = syncRuns.reduce((max, r) => Math.max(max, r.id), 0);
    try {
      const res = await triggerCatalogSync({
        dry_run: dryRun,
        sites: selectedSites.length ? selectedSites : undefined,
      });
      if (dryRun) setHasSimulated(true);
      const runs = await listCatalogSyncRuns(20);
      setSyncRuns(runs);
      const newRun = runs.find((r) => r.id > baselineId);
      if (newRun && newRun.status !== "running") {
        setNotice(
          `Synchronisation ${res.dry_run ? "(simulation) " : ""}terminée : ${STATUS_LABELS[newRun.status] ?? newRun.status}.`,
        );
        if (!dryRun) {
          await loadPrograms();
          if (selectedCode) await loadProgramDetail(selectedCode);
        }
      } else {
        setPendingSync({
          baselineId,
          dryRun,
          deadline: Date.now() + SYNC_POLL_TIMEOUT_MS,
        });
        setNotice(
          `${res.detail} (${res.dry_run ? "simulation — aucune écriture en base" : "synchronisation réelle"}). En attente du résultat…`,
        );
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur lors de la synchronisation.");
    } finally {
      setSyncing(false);
    }
  };

  const updateDraft = (index: number, patch: Partial<CourseDraft>) => {
    setDirtyCourses(true);
    setCourseDrafts((prev) => prev.map((item, i) => (i === index ? { ...item, ...patch } : item)));
  };

  const removeDraft = (index: number) => {
    setDirtyCourses(true);
    setCourseDrafts((prev) => prev.filter((_, i) => i !== index));
  };

  const addDraft = () => {
    setDirtyCourses(true);
    setCourseDrafts((prev) => [...prev, emptyCourseDraft()]);
  };

  const onSaveCourses = async () => {
    if (!programDetail) return;
    setError(undefined);
    setNotice(undefined);
    let payload;
    try {
      payload = buildProgramCoursesPayload(courseDrafts);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Données des matières invalides.");
      return;
    }
    setSavingCourses(true);
    try {
      const saved = await replaceProgramCourses(programDetail.code, payload);
      setCourseDrafts(saved.map(toCourseDraft));
      setDirtyCourses(false);
      setNotice(`Matières enregistrées pour ${programDetail.code} (${saved.length} matière(s)).`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur lors de l'enregistrement des matières.");
    } finally {
      setSavingCourses(false);
    }
  };

  const editableCourses = canEditProgramCourses(user?.role, programDetail?.institution.code);

  return (
    <RoleGuard audience={pageFor("/gestion/catalogue")!.audience} path="/gestion/catalogue">
      <main className="admin-shell">
        <section className="panel-card">
          <div className="panel-head">
            <div>
              <h1>Gestion des formations, tarifs et synchronisation</h1>
              <p className="muted">
                Le catalogue provient automatiquement des sites officiels : aucune saisie manuelle de formation
                n&apos;est autorisée. Seules les matières d&apos;une formation peuvent être corrigées ici.
              </p>
            </div>
            <button className="btn-secondary" onClick={() => void Promise.all([loadAdminData(), loadPrograms()])}>
              Actualiser
            </button>
          </div>

          {error && <p className="error">{error}</p>}
          {notice && <p className="notice">{notice}</p>}
        </section>

        <section className="panel-card">
          <h2>Sources officielles et synchronisation</h2>
          <div className="sources-grid">
            {sources.map((src) => {
              const checked = selectedSites.includes(src.code);
              return (
                <label key={src.code} className={`source-chip ${checked ? "active" : ""}`}>
                  <input type="checkbox" checked={checked} onChange={() => toggleSite(src.code)} />
                  <span>
                    <strong>{src.code}</strong> · {src.name}{" "}
                    <a href={src.url} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()}>
                      {src.url}
                    </a>
                  </span>
                </label>
              );
            })}
          </div>

          {canTriggerSync(user?.role) ? (
            <div className="sync-actions">
              <button
                className="btn-secondary"
                disabled={syncing || Boolean(pendingSync)}
                onClick={() => void onTriggerSync(true)}
              >
                {syncing || pendingSync ? "En cours…" : "1. Simuler la synchronisation (dry-run)"}
              </button>
              <button className="btn" disabled={syncing || Boolean(pendingSync)} onClick={() => void onTriggerSync(false)}>
                {syncing || pendingSync ? "En cours…" : "2. Lancer la synchronisation réelle"}
              </button>
              <span className="muted">
                {selectedSites.length ? `Sites sélectionnés : ${selectedSites.join(", ")}` : "Tous les sites configurés"}
                {hasSimulated
                  ? " · Simulation lancée"
                  : " · Lancez d'abord une simulation pour vérifier les changements"}
              </span>
            </div>
          ) : (
            <p className="muted">Seul un administrateur peut lancer une synchronisation.</p>
          )}
        </section>

        <section className="panel-card">
          <h2>Catalogue synchronisé et tarifs officiels</h2>
          <div className="filters-row">
            <label>
              Établissement
              <select value={filterInstitution} onChange={(e) => setFilterInstitution(e.target.value)}>
                <option value="">Tous</option>
                {institutions.map((inst) => (
                  <option key={inst.code} value={inst.code}>
                    {inst.code} — {inst.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Niveau
              <select value={filterLevel} onChange={(e) => setFilterLevel(e.target.value)}>
                <option value="">Tous</option>
                {Object.entries(LEVEL_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <div className="catalog-split">
            <div className="program-list">
              {programs.length === 0 ? (
                <p className="muted">Aucune formation synchronisée pour ces filtres.</p>
              ) : (
                programs.map((p) => (
                  <button
                    key={p.code}
                    type="button"
                    className={`program-item ${selectedCode === p.code ? "active" : ""}`}
                    onClick={() => setSelectedCode(p.code)}
                  >
                    <div className="program-item-top">
                      <span className="badge">{p.institution.code}</span>
                      <span className="badge neutral">{LEVEL_LABELS[p.level] ?? p.level}</span>
                      <span className="code">{p.code}</span>
                    </div>
                    <div className="program-item-name">{p.name}</div>
                  </button>
                ))
              )}
            </div>

            <div className="program-detail">
              {loadingDetail && <p className="muted">Chargement de la formation…</p>}
              {!loadingDetail && !programDetail && <p className="muted">Sélectionnez une formation.</p>}
              {!loadingDetail && programDetail && (
                <>
                  <div className="detail-header">
                    <div>
                      <h3>{programDetail.name}</h3>
                      <p className="muted">
                        {programDetail.code} · {programDetail.institution.code} ·{" "}
                        {LEVEL_LABELS[programDetail.level] ?? programDetail.level}
                        {programDetail.duration_years ? ` · ${programDetail.duration_years} ans` : ""}
                        {programDetail.language ? ` · ${programDetail.language}` : ""}
                      </p>
                    </div>
                    <span className={`badge ${programDetail.data_source === "scraped" ? "ok" : "warn"}`}>
                      {programDetail.data_source === "scraped" ? "Synchronisé" : "Verrouillé manuel"}
                    </span>
                  </div>

                  {programDetail.source_url && (
                    <p className="muted">
                      Source officielle :{" "}
                      <a href={programDetail.source_url} target="_blank" rel="noreferrer">
                        {programDetail.source_url}
                      </a>
                      {programDetail.last_synced_at
                        ? ` · Dernière synchro : ${new Date(programDetail.last_synced_at).toLocaleString("fr-FR")}`
                        : ""}
                    </p>
                  )}

                  {programDetail.description && <p className="description-box">{programDetail.description}</p>}

                  <h4>Tarifs enregistrés</h4>
                  {programDetail.fees.length === 0 ? (
                    <p className="muted">Aucun tarif enregistré pour cette formation.</p>
                  ) : (
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Année</th>
                          <th>Type</th>
                          <th>Montant</th>
                          <th>Statut</th>
                        </tr>
                      </thead>
                      <tbody>
                        {programDetail.fees.map((fee, idx) => (
                          <tr key={`${fee.academic_year}-${fee.fee_type}-${idx}`}>
                            <td>{fee.academic_year}</td>
                            <td>{fee.fee_type}</td>
                            <td>
                              {fee.amount} {fee.currency}
                            </td>
                            <td>{fee.is_official ? "Officiel" : "Non officiel"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}

                  <div className="courses-header">
                    <h4>Matières de la formation ({courseDrafts.length})</h4>
                    {editableCourses && (
                      <div className="courses-actions">
                        {dirtyCourses && <span className="muted">Modifications non enregistrées</span>}
                        <button type="button" className="btn-secondary" onClick={addDraft}>
                          + Ajouter une matière
                        </button>
                        <button
                          type="button"
                          className="btn"
                          disabled={savingCourses}
                          onClick={() => void onSaveCourses()}
                        >
                          {savingCourses ? "Enregistrement…" : "Enregistrer les matières"}
                        </button>
                      </div>
                    )}
                  </div>

                  {!editableCourses && (
                    <p className="muted">
                      Lecture seule : votre rôle ne permet pas de modifier les matières de cet établissement.
                    </p>
                  )}

                  {courseDrafts.length === 0 ? (
                    <p className="muted">Aucune matière enregistrée pour cette formation.</p>
                  ) : (
                    <div className="courses-list">
                      {courseDrafts.map((course, idx) => (
                        <div key={idx} className="course-editor">
                          <div className="course-grid">
                            <label>
                              Code
                              <input
                                value={course.code}
                                disabled={!editableCourses}
                                placeholder="ex. GI-S1-ALGO"
                                onChange={(e) => updateDraft(idx, { code: e.target.value })}
                              />
                            </label>
                            <label className="span-2">
                              Intitulé *
                              <input
                                value={course.name}
                                disabled={!editableCourses}
                                placeholder="Intitulé de la matière"
                                onChange={(e) => updateDraft(idx, { name: e.target.value })}
                              />
                            </label>
                            <label>
                              Semestre
                              <input
                                value={course.semester}
                                disabled={!editableCourses}
                                placeholder="S1"
                                onChange={(e) => updateDraft(idx, { semester: e.target.value })}
                              />
                            </label>
                            <label>
                              Crédits
                              <input
                                value={course.credits}
                                disabled={!editableCourses}
                                placeholder="6"
                                onChange={(e) => updateDraft(idx, { credits: e.target.value })}
                              />
                            </label>
                            <label>
                              Heures
                              <input
                                value={course.hours}
                                disabled={!editableCourses}
                                placeholder="48"
                                onChange={(e) => updateDraft(idx, { hours: e.target.value })}
                              />
                            </label>
                          </div>
                          <div className="course-grid">
                            <label className="span-2">
                              Compétences (une par ligne)
                              <textarea
                                rows={2}
                                value={course.competenciesText}
                                disabled={!editableCourses}
                                placeholder={"Algorithmique\nConcevoir, tester et déployer"}
                                onChange={(e) => updateDraft(idx, { competenciesText: e.target.value })}
                              />
                            </label>
                            <label className="checkbox-inline">
                              <input
                                type="checkbox"
                                checked={course.is_required}
                                disabled={!editableCourses}
                                onChange={(e) => updateDraft(idx, { is_required: e.target.checked })}
                              />
                              Obligatoire
                            </label>
                          </div>
                          <label className="course-desc">
                            Contenu / descriptif
                            <textarea
                              rows={2}
                              value={course.description}
                              disabled={!editableCourses}
                              onChange={(e) => updateDraft(idx, { description: e.target.value })}
                            />
                          </label>
                          {editableCourses && (
                            <div className="course-footer">
                              <button type="button" className="link danger" onClick={() => removeDraft(idx)}>
                                Supprimer cette matière
                              </button>
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </>
              )}
            </div>
          </div>
        </section>

        <section className="panel-card">
          <h2>Journal des synchronisations</h2>
          <button
            className="btn-secondary"
            style={{ alignSelf: "flex-start" }}
            onClick={() => void listCatalogSyncRuns(20).then(setSyncRuns)}
          >
            Actualiser le journal
          </button>
          {syncRuns.length === 0 ? (
            <p className="muted">Aucune synchronisation enregistrée pour l&apos;instant.</p>
          ) : (
            <table className="data-table">
              <thead>
                <tr>
                  <th>#</th>
                  <th>Mode</th>
                  <th>Déclencheur</th>
                  <th>Statut</th>
                  <th>Démarrée</th>
                  <th>Statistiques</th>
                  <th>Détails</th>
                </tr>
              </thead>
              <tbody>
                {syncRuns.map((run) => (
                  <tr key={run.id}>
                    <td>{run.id}</td>
                    <td>
                      <span className={`badge ${run.dry_run ? "neutral" : "ok"}`}>
                        {run.dry_run ? "Simulation" : "Réelle"}
                      </span>
                    </td>
                    <td>{run.trigger}</td>
                    <td>{STATUS_LABELS[run.status] ?? run.status}</td>
                    <td>{new Date(run.started_at).toLocaleString("fr-FR")}</td>
                    <td>
                      <code>{JSON.stringify(run.stats)}</code>
                    </td>
                    <td>
                      {run.changes.length > 0 || run.errors.length > 0 ? (
                        <details>
                          <summary>
                            {run.changes.length} changement(s), {run.errors.length} erreur(s)
                          </summary>
                          {run.changes.length > 0 && (
                            <pre className="json-pre">{JSON.stringify(run.changes, null, 2)}</pre>
                          )}
                          {run.errors.length > 0 && (
                            <ul className="error-list">
                              {run.errors.map((err, i) => (
                                <li key={i}>{err}</li>
                              ))}
                            </ul>
                          )}
                        </details>
                      ) : (
                        <span className="muted">—</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </main>
    </RoleGuard>
  );
}
