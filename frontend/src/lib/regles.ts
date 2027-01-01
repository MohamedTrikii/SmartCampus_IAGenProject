// Règles d'orientation (SA-87) : propositions tirées des pages officielles, validées par un responsable.
// Une proposition ne change rien tant qu'elle n'est pas enregistrée (POST /rules).
import { api } from "./api";

export type RuleInput = {
  kind: "eligibility" | "discount" | "required_info";
  name: string;
  institution_code: string | null;
  program_level: string | null;
  program_code: string | null;
  field: string;
  operator: string | null;
  value: unknown;
  discount_percent: string | null;
  fee_type: string | null;
  question: string | null;
  message: string | null;
  priority: number;
  is_active: boolean;
};
export type Rule = RuleInput & { id: number; created_at: string; updated_at: string };

type ProgramCondition = {
  program_code: string;
  program_name: string;
  institution_code: string;
  source_url: string | null;
  source_text: string | null;
};
export type RuleProposal = ProgramCondition & {
  name: string;
  field: string;
  operator: string;
  value: unknown;
  message: string;
  /** règle existante qui ne dit pas la même chose que la page officielle */
  replaces_rule_id: number | null;
  current_value: unknown;
};
export type RuleProposals = { proposals: RuleProposal[]; manual: ProgramCondition[] };

const FIELD_LABELS: Record<string, string> = {
  bac_section: "Section du bac",
  bac_average: "Moyenne du bac",
  math_grade: "Note de mathématiques",
  bac_year: "Année du bac",
  current_level: "Niveau actuel",
  interests: "Domaines d'intérêt",
  city: "Ville",
  payment_mode: "Mode de paiement",
};
const OPERATOR_LABELS: Record<string, string> = {
  eq: "égal à", neq: "différent de", in: "parmi", not_in: "hors de", gte: "au moins", gt: "plus de", lte: "au plus", lt: "moins de",
};

/** « Section du bac parmi : Mathématiques, Technique » */
export function conditionLabel(rule: { field: string; operator: string | null; value: unknown }): string {
  const value = Array.isArray(rule.value) ? rule.value.join(", ") : String(rule.value ?? "");
  const operator = OPERATOR_LABELS[rule.operator ?? ""] ?? rule.operator ?? "";
  return `${FIELD_LABELS[rule.field] ?? rule.field} ${operator} : ${value}`;
}

/** Règle à enregistrer : publiée (active) ou écartée (inactive, pour garder la trace de la décision). */
export function toRuleInput(p: RuleProposal, isActive: boolean): RuleInput {
  return {
    kind: "eligibility", name: p.name, institution_code: p.institution_code, program_level: null,
    program_code: p.program_code, field: p.field, operator: p.operator, value: p.value, discount_percent: null,
    fee_type: null, question: null, message: p.message, priority: 100, is_active: isActive,
  };
}

/** Le backend limite chaque responsable académique à son établissement ; admin et direction gèrent tout. */
export function canManageRule(role: string | null | undefined, institutionCode: string | null): boolean {
  if (role === "admin" || role === "direction") return true;
  return (role === "academic_iit" && institutionCode === "IIT") || (role === "academic_isb" && institutionCode === "ISB");
}

export const listRuleProposals = () => api.get<RuleProposals>("/rules/proposals");
export const listEligibilityRules = () => api.get<Rule[]>("/rules?kind=eligibility");

export function saveProposal(p: RuleProposal, isActive: boolean): Promise<Rule> {
  const body = toRuleInput(p, isActive);
  return p.replaces_rule_id ? api.put<Rule>(`/rules/${p.replaces_rule_id}`, body) : api.post<Rule>("/rules", body);
}

export function setRuleActive(rule: Rule, isActive: boolean): Promise<Rule> {
  const { id, created_at: _created, updated_at: _updated, ...body } = rule;
  return api.put<Rule>(`/rules/${id}`, { ...body, is_active: isActive });
}
