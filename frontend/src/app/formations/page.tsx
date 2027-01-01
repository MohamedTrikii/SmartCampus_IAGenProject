"use client";

import { useEffect, useState } from "react";
import {
  CatalogLevel,
  Institution,
  ProgramDetail,
  ProgramSummary,
  ProgramCourse,
  LEVEL_LABELS,
  formatCatalogAmount,
  getInstitutions,
  getProgram,
  getProgramCourses,
  listPrograms,
} from "@/lib/catalog";

export default function FormationsPage() {
  const [institutions, setInstitutions] = useState<Institution[]>([]);
  const [programs, setPrograms] = useState<ProgramSummary[]>([]);
  const [institutionFilter, setInstitutionFilter] = useState("");
  const [levelFilter, setLevelFilter] = useState<CatalogLevel | "">("");
  const [selectedCode, setSelectedCode] = useState<string | null>(null);
  const [detail, setDetail] = useState<ProgramDetail | null>(null);
  const [courses, setCourses] = useState<ProgramCourse[]>([]);
  const [loadingCatalog, setLoadingCatalog] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [error, setError] = useState<string>();
  const [detailError, setDetailError] = useState<string>();

  useEffect(() => {
    let active = true;
    getInstitutions()
      .then((institutionRows) => {
        if (!active) return;
        setInstitutions(institutionRows);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    setLoadingCatalog(true);
    setError(undefined);
    setSelectedCode(null);
    setDetail(null);
    setCourses([]);
    listPrograms(institutionFilter || undefined, levelFilter || undefined)
      .then((rows) => {
        if (active) setPrograms(rows);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoadingCatalog(false);
      });
    return () => {
      active = false;
    };
  }, [institutionFilter, levelFilter]);

  useEffect(() => {
    if (!selectedCode) return;
    let active = true;
    setLoadingDetail(true);
    setDetailError(undefined);
    Promise.all([getProgram(selectedCode), getProgramCourses(selectedCode)])
      .then(([program, programCourses]) => {
        if (!active) return;
        setDetail(program);
        setCourses(programCourses);
      })
      .catch((err: Error) => {
        if (active) setDetailError(err.message);
      })
      .finally(() => {
        if (active) setLoadingDetail(false);
      });
    return () => {
      active = false;
    };
  }, [selectedCode]);

  function resetFilters() {
    setInstitutionFilter("");
    setLevelFilter("");
  }

  return (
    <main className="catalog-page">
      <header className="catalog-header">
        <h1>Catalogue des formations</h1>
        <p className="muted">
          Consultez les établissements, les niveaux, les conditions d&apos;admission, les frais et les matières publiés
          par l&apos;application.
        </p>
      </header>

      {institutions.length > 0 && (
        <section className="catalog-institutions" aria-label="Établissements">
          <h2>Établissements</h2>
          <div className="institution-list">
            {institutions.map((institution) => (
              <article key={institution.code} className="institution-card">
                <strong>{institution.name}</strong>
                <span className="muted">{institution.city ?? "Ville non communiquée"} · {institution.code}</span>
              </article>
            ))}
          </div>
        </section>
      )}

      <form className="catalog-filters" onSubmit={(event) => event.preventDefault()}>
        <label>
          Établissement
          <select value={institutionFilter} onChange={(event) => setInstitutionFilter(event.target.value)}>
            <option value="">Tous les établissements</option>
            {institutions.map((institution) => (
              <option key={institution.code} value={institution.code}>
                {institution.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Niveau
          <select
            value={levelFilter}
            onChange={(event) => setLevelFilter(event.target.value as CatalogLevel | "")}
          >
            <option value="">Tous les niveaux</option>
            {(Object.keys(LEVEL_LABELS) as CatalogLevel[]).map((level) => (
              <option key={level} value={level}>
                {LEVEL_LABELS[level]}
              </option>
            ))}
          </select>
        </label>
        <button type="button" className="btn secondary" onClick={resetFilters}>
          Réinitialiser
        </button>
      </form>

      {error && <p className="error catalog-error" role="alert">{error}</p>}

      {loadingCatalog ? (
        <p className="muted catalog-loading" role="status">Chargement des formations…</p>
      ) : (
        <section className="catalog-layout" aria-label="Résultats du catalogue">
          <div className="catalog-list">
            <h2>Formations ({programs.length})</h2>
            {programs.length === 0 ? (
              <div className="catalog-empty">
                <strong>Aucune formation disponible.</strong>
                <p className="muted">
                  Le catalogue est actuellement vide ou aucune formation ne correspond à ces filtres.
                  Les informations officielles doivent être ajoutées avant publication.
                </p>
              </div>
            ) : (
              <ul className="program-list">
                {programs.map((program) => (
                  <li key={program.code}>
                    <button
                      type="button"
                      className={selectedCode === program.code ? "program-card active" : "program-card"}
                      onClick={() => setSelectedCode(program.code)}
                      aria-pressed={selectedCode === program.code}
                    >
                      <span>
                        <strong>{program.name}</strong>
                        <span className="muted">{program.institution.name} · {LEVEL_LABELS[program.level]}</span>
                      </span>
                      {program.duration_years && (
                        <span className="muted">{program.duration_years} ans</span>
                      )}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <aside className="program-detail" aria-live="polite">
            {!selectedCode && (
              <p className="muted">Sélectionnez une formation pour consulter sa fiche.</p>
            )}
            {loadingDetail && <p className="muted" role="status">Chargement de la fiche…</p>}
            {detailError && <p className="error" role="alert">{detailError}</p>}
            {!loadingDetail && detail && (
              <>
                <header>
                  <span className="muted">{detail.institution.name} · {detail.code}</span>
                  <h2>{detail.name}</h2>
                  {detail.specialization && <p className="muted">{detail.specialization}</p>}
                </header>

                {detail.description && <p>{detail.description}</p>}
                <dl className="program-meta">
                  <div><dt>Niveau</dt><dd>{LEVEL_LABELS[detail.level]}</dd></div>
                  {detail.duration_years && <div><dt>Durée</dt><dd>{detail.duration_years} ans</dd></div>}
                  {detail.language && <div><dt>Langue</dt><dd>{detail.language}</dd></div>}
                </dl>

                <section>
                  <h3>Conditions d&apos;admission</h3>
                  {detail.requirements.length === 0 ? (
                    <p className="muted">Conditions non communiquées.</p>
                  ) : (
                    detail.requirements.map((requirement, index) => (
                      <div className="detail-block" key={index}>
                        {requirement.required_diploma && <p><strong>Diplôme requis :</strong> {requirement.required_diploma}</p>}
                        {requirement.bac_sections.length > 0 && (
                          <p><strong>Sections du bac :</strong> {requirement.bac_sections.join(", ")}</p>
                        )}
                        {requirement.min_average !== null && (
                          <p><strong>Moyenne minimale :</strong> {requirement.min_average}</p>
                        )}
                        {requirement.notes && <p>{requirement.notes}</p>}
                      </div>
                    ))
                  )}
                </section>

                <section>
                  <h3>Frais</h3>
                  {detail.fees.length === 0 ? (
                    <p className="muted">Frais non communiqués.</p>
                  ) : (
                    <table className="catalog-fees">
                      <thead>
                        <tr><th>Type</th><th>Année</th><th>Montant</th><th>Statut</th></tr>
                      </thead>
                      <tbody>
                        {detail.fees.map((fee, index) => (
                          <tr key={`${fee.academic_year}-${fee.fee_type}-${index}`}>
                            <td>{fee.fee_type.replaceAll("_", " ")}</td>
                            <td>{fee.academic_year}</td>
                            <td>{formatCatalogAmount(fee.amount, fee.currency)}</td>
                            <td>
                              <span className={fee.is_official ? "official-badge" : "non-official-badge"}>
                                {fee.is_official ? "Officiel" : "Non officiel"}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                </section>

                <section>
                  <h3>Matières</h3>
                  {courses.length === 0 ? (
                    <p className="muted">Matières non communiquées.</p>
                  ) : (
                    <ul className="course-list">
                      {courses.map((course) => (
                        <li key={course.id}>
                          <strong>{course.name}</strong>
                          {course.code && <span className="muted"> · {course.code}</span>}
                          {course.semester && <span className="muted"> · {course.semester}</span>}
                          {course.description && <p>{course.description}</p>}
                          {(course.credits !== null || course.hours !== null) && (
                            <p className="muted">
                              {course.credits !== null && `${course.credits} crédits`}
                              {course.credits !== null && course.hours !== null && " · "}
                              {course.hours !== null && `${course.hours} heures`}
                            </p>
                          )}
                        </li>
                      ))}
                    </ul>
                  )}
                </section>

                {detail.source_url ? (
                  <a className="btn" href={detail.source_url} target="_blank" rel="noopener noreferrer">
                    Voir la source officielle
                  </a>
                ) : (
                  <p className="muted">Source officielle non communiquée.</p>
                )}
              </>
            )}
          </aside>
        </section>
      )}
    </main>
  );
}
