"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  CatalogFilters,
  durationLabel,
  fetchInstitutions,
  fetchPrograms,
  filterPrograms,
  filtersFromQuery,
  filtersToQuery,
  Institution,
  levelLabel,
  LEVELS,
  listHref,
  NO_FILTERS,
  programHref,
  ProgramSummary,
  rememberFilters,
} from "@/lib/formations";
import styles from "./formations.module.css";

/** Catalogue public des formations (SA-86) : liste filtrable, chaque formation ouvre sa fiche. */
export default function FormationsPage() {
  const [programs, setPrograms] = useState<ProgramSummary[]>();
  const [institutions, setInstitutions] = useState<Institution[]>([]);
  const [filters, setFilters] = useState<CatalogFilters>(NO_FILTERS);
  const [error, setError] = useState<string>();

  const load = useCallback(async () => {
    setError(undefined);
    try {
      const [items, places] = await Promise.all([fetchPrograms(), fetchInstitutions()]);
      setPrograms(items);
      setInstitutions(places);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    const initial = filtersFromQuery(window.location.search);
    setFilters(initial);
    rememberFilters(initial);
    void load();
  }, [load]);

  function update(patch: Partial<CatalogFilters>) {
    const next = { ...filters, ...patch };
    setFilters(next);
    rememberFilters(next);
    window.history.replaceState(null, "", listHref());
  }

  const visible = useMemo(() => filterPrograms(programs ?? [], filters), [programs, filters]);
  const filtered = filtersToQuery(filters) !== "";

  return (
    <main className="auth-card orientation">
      <h1>Formations et tarifs</h1>
      <p className="muted">
        Formations reprises des sites officiels. Ouvrez une fiche pour voir les conditions, les frais et les matières.
      </p>

      <div className={styles.filters} role="search">
        <label>
          Recherche
          <input type="search" value={filters.search} maxLength={100} placeholder="ex. génie civil"
            onChange={(e) => update({ search: e.target.value })} />
        </label>
        <label>
          Établissement
          <select value={filters.institution} onChange={(e) => update({ institution: e.target.value })}>
            <option value="">Tous les établissements</option>
            {institutions.map((i) => <option key={i.code} value={i.code}>{i.code} — {i.name}</option>)}
          </select>
        </label>
        <label>
          Niveau
          <select value={filters.level} onChange={(e) => update({ level: e.target.value })}>
            <option value="">Tous les niveaux</option>
            {Object.entries(LEVELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
      </div>

      {error && (
        <p className="error" role="alert">
          {error} <button type="button" className="link-inline" onClick={() => void load()}>Réessayer</button>
        </p>
      )}
      {!programs && !error && <p className="muted">Chargement des formations…</p>}

      {programs && (
        <>
          <p className="muted" aria-live="polite">
            {visible.length} formation{visible.length > 1 ? "s" : ""}
            {filtered && (
              <> · <button type="button" className="link-inline" onClick={() => update(NO_FILTERS)}>Effacer les filtres</button></>
            )}
          </p>
          {visible.length === 0 && (
            <p>{filtered ? "Aucune formation ne correspond à ces filtres." : "Le catalogue est vide pour le moment."}</p>
          )}
          <ul className={styles.list}>
            {visible.map((p) => (
              <li key={p.code}>
                <Link href={programHref(p.code)} className={styles.card}>
                  <strong>{p.name}</strong>
                  <span className={styles.tags}>
                    <span className={styles.tag}>{p.institution.code}</span>
                    <span className={styles.tag}>{levelLabel(p.level)}</span>
                  </span>
                  {/* dans la liste, une durée absente du site n'est pas répétée à chaque ligne : la fiche le dit */}
                  {p.duration_years !== null && <span className="muted">Durée : {durationLabel(p.duration_years)}</span>}
                </Link>
              </li>
            ))}
          </ul>
        </>
      )}
    </main>
  );
}
