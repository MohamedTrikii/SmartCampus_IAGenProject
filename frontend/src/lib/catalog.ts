import { api } from "./api";

export type CatalogLevel = "licence" | "prepa" | "ingenieur" | "master" | "autre";

export type Institution = {
  code: string;
  name: string;
  city: string | null;
};

export type AdmissionRequirement = {
  bac_sections: string[];
  min_average: string | null;
  required_diploma: string | null;
  notes: string | null;
};

export type ProgramFee = {
  academic_year: string;
  fee_type: string;
  amount: string;
  currency: string;
  is_official: boolean;
};

export type ProgramSummary = {
  code: string;
  name: string;
  level: CatalogLevel;
  duration_years: number | null;
  institution: Institution;
};

export type ProgramDetail = {
  code: string;
  name: string;
  level: CatalogLevel;
  specialization: string | null;
  duration_years: number | null;
  language: string | null;
  description: string | null;
  career_outcomes: string[];
  bridges: string[];
  source_url: string | null;
  institution: Institution;
  requirements: AdmissionRequirement[];
  fees: ProgramFee[];
  data_source: string;
  last_synced_at: string | null;
  updated_at: string;
};

export type ProgramCourse = {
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

export const LEVEL_LABELS: Record<CatalogLevel, string> = {
  licence: "Licence",
  prepa: "Prépa",
  ingenieur: "Ingénierie",
  master: "Master",
  autre: "Autre",
};

export function buildProgramQuery(institution?: string, level?: CatalogLevel): string {
  const params = new URLSearchParams();
  if (institution) params.set("institution", institution);
  if (level) params.set("level", level);
  const query = params.toString();
  return query ? `/programs?${query}` : "/programs";
}

export function formatCatalogAmount(amount: string | null, currency = "TND"): string {
  if (amount === null || !/^-?\d+(\.\d+)?$/.test(amount)) return "Non communiqué";
  const [whole, decimals] = amount.split(".");
  const sign = whole.startsWith("-") ? "-" : "";
  const digits = whole.replace("-", "");
  const groups: string[] = [];
  for (let end = digits.length; end > 0; end -= 3) {
    groups.unshift(digits.slice(Math.max(0, end - 3), end));
  }
  return `${sign}${groups.join("\u202f")}${decimals ? "," + decimals : ""} ${currency}`;
}

export const getInstitutions = () => api.get<Institution[]>("/institutions");
export const listPrograms = (institution?: string, level?: CatalogLevel) =>
  api.get<ProgramSummary[]>(buildProgramQuery(institution, level).replace(/^\/programs/, "/programs"));
export const getProgram = (code: string) => api.get<ProgramDetail>(`/programs/${encodeURIComponent(code)}`);
export const getProgramCourses = (code: string) =>
  api.get<ProgramCourse[]>(`/programs/${encodeURIComponent(code)}/courses`);
