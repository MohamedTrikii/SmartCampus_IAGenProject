"use client";

import Link from "next/link";
import { FormEvent, useEffect, useRef, useState } from "react";
import {
  BAC_SECTIONS,
  CURRENT_LEVELS,
  EMPTY_FILTERS,
  EMPTY_FORM,
  Evaluation,
  FIELD_LABELS,
  Filters,
  INSTITUTIONS,
  LEVEL_LABELS,
  ProfileField,
  ProfileForm,
  ProgramLevel,
  ProgramResult,
  STATUS_LABELS,
  displayStatus,
  buildProfile,
  evaluateOrientation,
  FEES_NOTE,
  feeLabel,
  feePeriod,
  formatAmount,
  formatPercent,
  groupByStatus,
  savedForm,
} from "@/lib/orientation";

/**
 * Orientation personnalisée (SA-87) : le candidat donne ce qu'il sait de son profil, le backend applique les
 * règles publiées (POST /orientation/evaluate) et renvoie une pré-orientation indicative par formation.
 * Page publique : aucun compte n'est nécessaire, rien n'est enregistré côté serveur.
 */
export default function OrientationPage() {
  const [form, setForm] = useState<ProfileForm>(EMPTY_FORM);
  const [filters, setFilters] = useState<Filters>(EMPTY_FILTERS);
  const [errors, setErrors] = useState<Partial<Record<ProfileField, string>>>({});
  const [result, setResult] = useState<Evaluation | null>(null);
  const [error, setError] = useState<string>();
  const [loading, setLoading] = useState(false);
  const resultsRef = useRef<HTMLElement>(null);

  useEffect(() => {
    const saved = savedForm.load();
    setForm(saved.form);
    setFilters(saved.filters);
  }, []);

  function update<K extends keyof ProfileForm>(field: K, value: ProfileForm[K]) {
    setForm((f) => ({ ...f, [field]: value }));
    setErrors((e) => ({ ...e, [field]: undefined }));
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    const built = buildProfile(form);
    if (!built.ok) {
      setErrors(built.errors);
      return;
    }
    setErrors({});
    setError(undefined);
    setLoading(true);
    savedForm.save(form, filters);
    try {
      setResult(await evaluateOrientation(built.profile, filters));
      requestAnimationFrame(() => resultsRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }

  function reset() {
    setForm(EMPTY_FORM);
    setFilters(EMPTY_FILTERS);
    setErrors({});
    setResult(null);
    savedForm.clear();
  }

  function focusField(field: ProfileField) {
    document.getElementById(`field-${field}`)?.focus();
  }

  const field = (name: ProfileField) => ({
    id: `field-${name}`,
    "aria-invalid": errors[name] ? true : undefined,
    "aria-describedby": errors[name] ? `error-${name}` : undefined,
  });
  const fieldError = (name: ProfileField) =>
    errors[name] && (
      <span id={`error-${name}`} className="error">
        {FIELD_LABELS[name]} : {errors[name]}
      </span>
    );

  return (
    <main className="auth-card orientation">
      <h1>Orientation personnalisée</h1>
      <p className="muted">
        Renseignez ce que vous savez déjà : tous les champs sont facultatifs. Nous vous indiquons les formations de
        l&apos;IIT, de l&apos;ISB, de l&apos;ISA et de 2I2S accessibles avec votre profil, les informations manquantes et les frais connus.
      </p>

      <form className="orientation-form" onSubmit={submit} noValidate>
        <fieldset>
          <legend>Votre bac</legend>
          <label>
            {FIELD_LABELS.bac_section}
            <input {...field("bac_section")} list="bac-sections" value={form.bac_section} maxLength={100}
              onChange={(e) => update("bac_section", e.target.value)} placeholder="ex. Mathématiques" />
            <datalist id="bac-sections">
              {BAC_SECTIONS.map((s) => <option key={s} value={s} />)}
            </datalist>
          </label>
          <label>
            {FIELD_LABELS.bac_average} (sur 20)
            <input {...field("bac_average")} inputMode="decimal" value={form.bac_average}
              onChange={(e) => update("bac_average", e.target.value)} placeholder="ex. 14,5" />
            {fieldError("bac_average")}
          </label>
          <label>
            {FIELD_LABELS.math_grade} (sur 20)
            <input {...field("math_grade")} inputMode="decimal" value={form.math_grade}
              onChange={(e) => update("math_grade", e.target.value)} placeholder="ex. 15" />
            {fieldError("math_grade")}
          </label>
          <label>
            {FIELD_LABELS.bac_year}
            <input {...field("bac_year")} inputMode="numeric" value={form.bac_year}
              onChange={(e) => update("bac_year", e.target.value)} placeholder="ex. 2026" />
            {fieldError("bac_year")}
          </label>
        </fieldset>

        <fieldset>
          <legend>Votre situation</legend>
          <label>
            {FIELD_LABELS.current_level}
            <input {...field("current_level")} list="current-levels" value={form.current_level} maxLength={50}
              onChange={(e) => update("current_level", e.target.value)} placeholder="ex. Terminale" />
            <datalist id="current-levels">
              {CURRENT_LEVELS.map((s) => <option key={s} value={s} />)}
            </datalist>
          </label>
          <label>
            {FIELD_LABELS.interests}
            <input {...field("interests")} value={form.interests}
              onChange={(e) => update("interests", e.target.value)} placeholder="ex. informatique, génie civil" />
          </label>
          <label>
            {FIELD_LABELS.city}
            <input {...field("city")} value={form.city} maxLength={100}
              onChange={(e) => update("city", e.target.value)} placeholder="ex. Sfax" />
          </label>
          <label>
            {FIELD_LABELS.payment_mode}
            <select {...field("payment_mode")} value={form.payment_mode}
              onChange={(e) => update("payment_mode", e.target.value as ProfileForm["payment_mode"])}>
              <option value="">Je ne sais pas encore</option>
              <option value="full">En une seule fois</option>
              <option value="installments">En plusieurs tranches</option>
            </select>
          </label>
        </fieldset>

        <fieldset>
          <legend>Formations à comparer</legend>
          <label>
            Établissement
            <select value={filters.institution_code}
              onChange={(e) => setFilters((f) => ({ ...f, institution_code: e.target.value as Filters["institution_code"] }))}>
              <option value="">Tous les établissements</option>
              {INSTITUTIONS.map((code) => <option key={code} value={code}>{code}</option>)}
            </select>
          </label>
          <label>
            Niveau
            <select value={filters.program_level}
              onChange={(e) => setFilters((f) => ({ ...f, program_level: e.target.value as Filters["program_level"] }))}>
              <option value="">Tous les niveaux</option>
              {(Object.keys(LEVEL_LABELS) as ProgramLevel[]).map((level) => (
                <option key={level} value={level}>{LEVEL_LABELS[level]}</option>
              ))}
            </select>
          </label>
        </fieldset>

        <div className="orientation-actions">
          <button type="submit" className="btn" disabled={loading}>
            {loading ? "Calcul en cours…" : "Voir mes formations"}
          </button>
          <button type="button" className="link" onClick={reset}>Effacer</button>
        </div>
        {error && <p className="error" role="alert">{error}</p>}
      </form>

      {result && (
        <section ref={resultsRef} className="orientation-results" aria-live="polite">
          <p className="notice">{result.disclaimer}</p>

          {result.questions.length > 0 && (
            <>
              <h2>Pour affiner le résultat</h2>
              <ul className="questions">
                {result.questions.map((q) => (
                  <li key={q.field}>
                    <button type="button" className="link-inline" onClick={() => focusField(q.field)}>
                      {q.question}
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}

          {result.programs.length === 0 && (
            <p className="muted">Aucune formation active ne correspond à ces filtres.</p>
          )}
          {groupByStatus(result.programs).map((group) => (
            <div key={group.status}>
              <h2>{STATUS_LABELS[group.status]} ({group.programs.length})</h2>
              {group.status === "sans_condition" && (
                <p className="muted">
                  Nous ne pouvons pas dire si votre profil convient : vérifiez les conditions auprès de l&apos;établissement.
                </p>
              )}
              <ul className="program-results">
                {group.programs.map((p) => <ProgramCard key={p.code} program={p} />)}
              </ul>
            </div>
          ))}

          {result.programs.some((p) => p.fees.length > 0) && <p className="muted">{FEES_NOTE}</p>}
          <p className="muted">
            Une question sur une formation ? Posez-la dans le <Link href="/">chat</Link>.
          </p>
        </section>
      )}
    </main>
  );
}

function ProgramCard({ program }: { program: ProgramResult }) {
  return (
    <li className={`program-result ${displayStatus(program)}`}>
      <div className="program-head">
        <strong>{program.name}</strong>
        <span className="muted">{program.institution} · {program.code}</span>
      </div>

      {program.reasons.length > 0 && (
        <ul className="reasons">
          {program.reasons.map((r) => <li key={r}>{r}</li>)}
        </ul>
      )}
      {program.reasons.length === 0 && program.conditions?.map((c) => <p key={c} className="muted">{c}</p>)}
      {program.missing_fields.length > 0 && (
        <p className="muted">
          À préciser : {program.missing_fields.map((f) => FIELD_LABELS[f] ?? f).join(", ")}
        </p>
      )}

      {program.fees.length > 0 ? (
        <table className="fees">
          <thead>
            <tr><th>Frais</th><th>Montant</th><th>Après remise</th></tr>
          </thead>
          <tbody>
            {program.fees.map((fee) => (
              <tr key={`${fee.fee_type}-${fee.academic_year}`}>
                <td>{feeLabel(fee.fee_type)} <span className="muted">{fee.academic_year}</span></td>
                <td>{formatAmount(fee.amount, fee.currency)}{feePeriod(fee.fee_type)}</td>
                <td>
                  {fee.discount_percent
                    ? <>{formatAmount(fee.final_amount, fee.currency)}{feePeriod(fee.fee_type)} <span className="muted">(−{formatPercent(fee.discount_percent)})</span></>
                    : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="muted">Frais : non communiqués.</p>
      )}

      {program.possible_discounts.length > 0 && (
        <p className="muted">Remises possibles : {program.possible_discounts.join(" · ")}</p>
      )}
    </li>
  );
}
