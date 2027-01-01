// Catalogue public des formations et des tarifs (SA-86) : lecture seule, données de l'API uniquement.
// Une donnée absente s'affiche « non communiquée », jamais une valeur inventée.
import { api } from "./api";
import { FEES_NOTE } from "./orientation";

export const NOT_PROVIDED = "non communiquée";

export type Institution = { code: string; name: string; city: string | null };
export type ProgramSummary = {
  code: string;
  name: string;
  level: string;
  duration_years: number | null;
  institution: Institution;
};
/** Décimaux en chaînes (« 12.50 »), comme l'API. */
export type Requirement = {
  bac_sections: string[];
  min_average: string | null;
  required_diploma: string | null;
  notes: string | null;
};
export type Fee = { academic_year: string; fee_type: string; amount: string; currency: string; is_official: boolean };
export type ProgramDetail = ProgramSummary & {
  specialization: string | null;
  language: string | null;
  description: string | null;
  career_outcomes: string[];
  bridges: string[];
  source_url: string | null;
  requirements: Requirement[];
  fees: Fee[];
  last_synced_at: string | null;
};
export type Course = {
  id: number;
  code: string | null;
  name: string;
  semester: string | null;
  description: string | null;
  competencies: string[];
  credits: string | null;
  hours: string | null;
  is_required: boolean;
  position: number;
};

/** Mêmes valeurs que ProgramLevel côté backend, dans l'ordre d'affichage. */
export const LEVELS: Record<string, string> = {
  licence: "Licence",
  prepa: "Prépa",
  ingenieur: "Ingénierie",
  master: "Master",
  autre: "Autre",
};
export const levelLabel = (level: string) => LEVELS[level] ?? level;

export const fetchInstitutions = () => api.get<Institution[]>("/institutions");
export const fetchPrograms = () => api.get<ProgramSummary[]>("/programs");
export const fetchProgram = (code: string) => api.get<ProgramDetail>(`/programs/${encodeURIComponent(code)}`);
export const fetchCourses = (code: string) => api.get<Course[]>(`/programs/${encodeURIComponent(code)}/courses`);

export const programHref = (code: string) => `/formations/${encodeURIComponent(code)}`;

// --- filtres --------------------------------------------------------------------
export type CatalogFilters = { institution: string; level: string; search: string };
export const NO_FILTERS: CatalogFilters = { institution: "", level: "", search: "" };

/** Sans accents ni majuscules : « genie » trouve « Génie civil ». */
const normalize = (text: string) =>
  text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();

export function filterPrograms(programs: ProgramSummary[], filters: CatalogFilters): ProgramSummary[] {
  const words = normalize(filters.search).split(/\s+/).filter(Boolean);
  return programs.filter((p) => {
    if (filters.institution && p.institution.code !== filters.institution) return false;
    if (filters.level && p.level !== filters.level) return false;
    const text = normalize(`${p.name} ${p.code}`);
    return words.every((w) => text.includes(w));
  });
}

/** Filtres gardés dans l'adresse : le retour depuis une fiche les retrouve et le lien se partage. */
export function filtersToQuery(filters: CatalogFilters): string {
  const params = new URLSearchParams();
  if (filters.institution) params.set("etablissement", filters.institution);
  if (filters.level) params.set("niveau", filters.level);
  if (filters.search.trim()) params.set("recherche", filters.search.trim());
  const query = params.toString();
  return query ? `?${query}` : "";
}

export function filtersFromQuery(query: string): CatalogFilters {
  const params = new URLSearchParams(query);
  return {
    institution: params.get("etablissement") ?? "",
    level: params.get("niveau") ?? "",
    search: params.get("recherche") ?? "",
  };
}

let lastQuery = "";
/** Retient les filtres de la liste le temps de la visite : la fiche y ramène avec `listHref()`. */
export function rememberFilters(filters: CatalogFilters) {
  lastQuery = filtersToQuery(filters);
}
export const listHref = () => `/formations${lastQuery}`;

// --- affichage ------------------------------------------------------------------
export function durationLabel(years: number | null): string {
  if (years === null) return NOT_PROVIDED;
  return `${years} an${years > 1 ? "s" : ""}`;
}

/** « 12.50 » → « 12,5 » ; « 6.00 » → « 6 ». */
export function formatDecimal(value: string): string {
  return value.includes(".") ? value.replace(/\.?0+$/, "").replace(".", ",") : value;
}

/** Conditions publiées, une ligne par information connue (liste vide : rien n'est publié). */
export function requirementLines(requirement: Requirement): string[] {
  const lines: string[] = [];
  if (requirement.bac_sections.length) lines.push(`Sections du bac : ${requirement.bac_sections.join(", ")}`);
  if (requirement.min_average !== null) lines.push(`Moyenne minimale : ${formatDecimal(requirement.min_average)} / 20`);
  if (requirement.required_diploma) lines.push(`Diplôme demandé : ${requirement.required_diploma}`);
  if (requirement.notes) lines.push(requirement.notes);
  return lines;
}

/** Statut d'un montant : `is_official = false` est une valeur de test, jamais présentée comme officielle. */
export const feeStatus = (fee: Fee) => (fee.is_official ? "Officiel" : "Non officiel");
export const UNOFFICIAL_FEES_NOTE =
  "Un montant « Non officiel » ne vient pas des sites officiels : ne pas s'y fier sans confirmation de l'établissement.";

/** Mentions sous le tableau des frais, selon les montants réellement affichés. */
export function feesNotes(fees: Fee[]): string[] {
  const notes: string[] = [];
  if (fees.some((f) => f.is_official)) notes.push(FEES_NOTE);
  if (fees.some((f) => !f.is_official)) notes.push(UNOFFICIAL_FEES_NOTE);
  return notes;
}

/** Matières rangées par semestre, dans l'ordre du programme ; celles sans semestre à la fin. */
export function groupBySemester(courses: Course[]): { semester: string | null; courses: Course[] }[] {
  const groups = new Map<string | null, Course[]>();
  for (const course of [...courses].sort((a, b) => a.position - b.position)) {
    const key = course.semester?.trim() || null;
    groups.set(key, [...(groups.get(key) ?? []), course]);
  }
  return [...groups]
    .map(([semester, items]) => ({ semester, courses: items }))
    .sort((a, b) => Number(a.semester === null) - Number(b.semester === null));
}

/** Lien vers la source officielle : seulement une adresse web (jamais « javascript: »). */
export function officialLink(url: string | null): string | null {
  return url && /^https?:\/\//i.test(url) ? url : null;
}
