// Orientation personnalisée (SA-87) : profil du candidat → POST /orientation/evaluate (public).
// Le backend applique les règles publiées par les responsables (SA-83) : le résultat est une
// PRÉ-ORIENTATION indicative, jamais une décision d'admission.
import { api } from "./api";

/** Profil envoyé au backend (ProfileIn) : tout est facultatif, ce qui manque est demandé. */
export type Profile = {
  bac_section?: string;
  bac_average?: number;
  math_grade?: number;
  bac_year?: number;
  current_level?: string;
  interests?: string[];
  city?: string;
  payment_mode?: "full" | "installments";
};

export type ProfileField = keyof Profile;
export type ProgramLevel = "licence" | "prepa" | "ingenieur" | "master";
export type OrientationStatus = "eligible" | "a_completer" | "non_eligible";

export type Question = { field: ProfileField; question: string; priority: number };
/** Montants en chaînes (« 900.00 ») : aucun arrondi flottant, comme l'API catalogue. */
export type FeeResult = {
  fee_type: string;
  academic_year: string;
  amount: string;
  currency: string;
  discount_percent: string | null;
  discount_rule: string | null;
  final_amount: string | null;
};
export type ProgramResult = {
  code: string;
  name: string;
  institution: string;
  status: OrientationStatus;
  reasons: string[];
  missing_fields: ProfileField[];
  fees: FeeResult[];
  possible_discounts: string[];
  /** conditions publiées, même quand elles sont remplies : elles peuvent contenir une réserve */
  conditions?: string[];
  /** false : aucun responsable n'a saisi de condition d'accès, « eligible » ne veut alors rien dire */
  has_conditions?: boolean;
};
export type Evaluation = { questions: Question[]; programs: ProgramResult[]; disclaimer: string };

/** Valeurs saisies dans le formulaire (toujours des chaînes, comme les champs HTML). */
export type ProfileForm = Record<Exclude<ProfileField, "payment_mode">, string> & { payment_mode: "" | "full" | "installments" };
export const INSTITUTIONS = ["IIT", "ISB", "ISA", "2I2S"] as const;
export type Filters = { institution_code: "" | (typeof INSTITUTIONS)[number]; program_level: "" | ProgramLevel };

export const EMPTY_FORM: ProfileForm = {
  bac_section: "",
  bac_average: "",
  math_grade: "",
  bac_year: "",
  current_level: "",
  interests: "",
  city: "",
  payment_mode: "",
};
export const EMPTY_FILTERS: Filters = { institution_code: "", program_level: "" };

export const FIELD_LABELS: Record<ProfileField, string> = {
  bac_section: "Section du bac",
  bac_average: "Moyenne générale du bac",
  math_grade: "Note de mathématiques au bac",
  bac_year: "Année du bac",
  current_level: "Niveau actuel",
  interests: "Domaines qui vous intéressent",
  city: "Ville",
  payment_mode: "Paiement des frais",
};

/** Suggestions de saisie seulement : le backend compare sans tenir compte des accents ni de la casse. */
export const BAC_SECTIONS = [
  "Mathématiques",
  "Sciences expérimentales",
  "Sciences techniques",
  "Informatique",
  "Économie et gestion",
  "Lettres",
  "Sport",
];
export const CURRENT_LEVELS = ["Terminale", "Bac obtenu", "Licence en cours", "Licence obtenue"];
export const LEVEL_LABELS: Record<ProgramLevel, string> = {
  licence: "Licence",
  prepa: "Prépa",
  ingenieur: "Ingénierie",
  master: "Master",
};

/** Groupes affichés : une formation sans condition saisie n'est jamais présentée comme accessible. */
export type DisplayStatus = OrientationStatus | "sans_condition";
export const displayStatus = (p: ProgramResult): DisplayStatus => (p.has_conditions === false ? "sans_condition" : p.status);
export const STATUS_ORDER: readonly DisplayStatus[] = ["eligible", "a_completer", "sans_condition", "non_eligible"];
export const STATUS_LABELS: Record<DisplayStatus, string> = {
  eligible: "Accessibles avec votre profil",
  a_completer: "À compléter : il manque des informations",
  sans_condition: "Conditions d'accès non renseignées",
  non_eligible: "Conditions non remplies",
};

export type BuildResult = { ok: true; profile: Profile } | { ok: false; errors: Partial<Record<ProfileField, string>> };

function grade(raw: string): number | null | undefined {
  const text = raw.trim().replace(",", ".");
  if (!text) return undefined;
  const value = Number(text);
  return Number.isFinite(value) && value >= 0 && value <= 20 ? value : null;
}

/** Formulaire → profil : champs vides retirés, notes « 14,5 » acceptées, valeurs hors limites refusées. */
export function buildProfile(form: ProfileForm, thisYear = new Date().getFullYear()): BuildResult {
  const profile: Profile = {};
  const errors: Partial<Record<ProfileField, string>> = {};

  for (const field of ["bac_section", "current_level", "city"] as const) {
    const value = form[field].trim();
    if (value) profile[field] = value;
  }
  for (const field of ["bac_average", "math_grade"] as const) {
    const value = grade(form[field]);
    if (value === null) errors[field] = "une note entre 0 et 20";
    else if (value !== undefined) profile[field] = value;
  }
  const year = form.bac_year.trim();
  if (year) {
    const value = Number(year);
    if (Number.isInteger(value) && value >= 1990 && value <= thisYear + 1) profile.bac_year = value;
    else errors.bac_year = `une année entre 1990 et ${thisYear + 1}`;
  }
  const interests = form.interests
    .split(/[,;\n]/)
    .map((s) => s.trim())
    .filter(Boolean);
  if (interests.length) profile.interests = [...new Set(interests)];
  if (form.payment_mode) profile.payment_mode = form.payment_mode;

  return Object.keys(errors).length ? { ok: false, errors } : { ok: true, profile };
}

/** Formations rangées par statut, dans l'ordre de STATUS_ORDER (groupes vides retirés). */
export function groupByStatus(programs: ProgramResult[]): { status: DisplayStatus; programs: ProgramResult[] }[] {
  return STATUS_ORDER.map((status) => ({ status, programs: programs.filter((p) => displayStatus(p) === status) })).filter(
    (group) => group.programs.length > 0,
  );
}

/** « 1000.00 » + « TND » → « 1 000,00 TND », sans passer par un nombre flottant. */
export function formatAmount(amount: string | null, currency = "TND"): string {
  if (amount === null || !/^-?\d+(\.\d+)?$/.test(amount)) return "non communiqué";
  const [whole, decimals] = amount.split(".");
  const sign = whole.startsWith("-") ? "-" : "";
  const digits = whole.replace("-", "");
  const groups: string[] = [];
  for (let end = digits.length; end > 0; end -= 3) groups.unshift(digits.slice(Math.max(0, end - 3), end));
  const fraction = decimals ? "," + decimals : "";
  return `${sign}${groups.join("\u202f")}${fraction} ${currency}`;
}

/** « 10.00 » → « 10 % », « 12.50 » → « 12,5 % ». */
export function formatPercent(percent: string): string {
  let [whole, decimals = ""] = percent.split(".");
  while (decimals.endsWith("0")) decimals = decimals.slice(0, -1);
  return `${whole}${decimals ? "," + decimals : ""} %`;
}

/** Montants affichés comme sur les sites officiels : indicatifs, à confirmer auprès de l'établissement. */
export const FEES_NOTE =
  "Montants indicatifs, repris tels qu'affichés sur les sites officiels : à confirmer auprès de l'établissement.";

function splitFeeType(feeType: string): { base: string; intl: boolean } {
  const intl = feeType.endsWith("_intl");
  return { base: intl ? feeType.slice(0, -"_intl".length) : feeType, intl };
}

/**
 * Types de frais du catalogue (backend/app/scraping/extractor.py) : « scolarite_9_mois » (« 667DT/9 mois » sur le
 * site), « inscription », suffixe « _intl » pour les étudiants internationaux. Type inconnu : affiché lisiblement.
 */
export function feeLabel(feeType: string): string {
  const { base, intl } = splitFeeType(feeType);
  let label: string;
  if (/^scolarite_\d+_mois$/.test(base)) label = "Scolarité";
  else if (base === "inscription") label = "Inscription";
  else label = base.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
  return intl ? `${label}, étudiants internationaux` : label;
}

/**
 * Période écrite par le site (« / 9 mois »), recopiée sans interprétation : le site ne dit pas si le montant est
 * mensuel ou pour toute la période, on n'invente donc pas de total.
 */
export function feePeriod(feeType: string): string {
  const months = /^scolarite_(\d+)_mois$/.exec(splitFeeType(feeType).base);
  return months ? ` / ${months[1]} mois` : "";
}

export function evaluateOrientation(profile: Profile, filters: Filters): Promise<Evaluation> {
  return api.post<Evaluation>("/orientation/evaluate", {
    profile,
    institution_code: filters.institution_code || null,
    program_level: filters.program_level || null,
  });
}

// Le profil saisi est gardé le temps de l'onglet (sessionStorage) : notes et moyenne ne restent pas sur un poste partagé.
const FORM_KEY = "smartcampus_orientation";

export const savedForm = {
  load(): { form: ProfileForm; filters: Filters } {
    try {
      const raw = window.sessionStorage.getItem(FORM_KEY);
      if (!raw) return { form: EMPTY_FORM, filters: EMPTY_FILTERS };
      const parsed = JSON.parse(raw) as { form?: Partial<ProfileForm>; filters?: Partial<Filters> };
      return { form: { ...EMPTY_FORM, ...parsed.form }, filters: { ...EMPTY_FILTERS, ...parsed.filters } };
    } catch {
      return { form: EMPTY_FORM, filters: EMPTY_FILTERS };
    }
  },
  save(form: ProfileForm, filters: Filters) {
    window.sessionStorage.setItem(FORM_KEY, JSON.stringify({ form, filters }));
  },
  clear() {
    window.sessionStorage.removeItem(FORM_KEY);
  },
};
