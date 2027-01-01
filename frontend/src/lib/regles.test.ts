import { describe, expect, it } from "vitest";
import { canManageRule, conditionLabel, RuleProposal, toRuleInput } from "./regles";

const PROPOSAL: RuleProposal = {
  program_code: "IIT-TEST", program_name: "Licence test", institution_code: "IIT", source_url: null, source_text: null,
  name: "Bac accepté : Licence test", field: "bac_section", operator: "in", value: ["Mathématiques", "Technique"],
  message: "Sections du bac indiquées par l'établissement.", replaces_rule_id: null, current_value: null,
};

describe("règles d'orientation (SA-87)", () => {
  it("affiche la condition en français", () => {
    expect(conditionLabel(PROPOSAL)).toBe("Section du bac parmi : Mathématiques, Technique");
    expect(conditionLabel({ field: "bac_average", operator: "gte", value: 12 })).toBe("Moyenne du bac au moins : 12");
  });

  it("recopie la proposition sans la modifier, publiée ou écartée", () => {
    const published = toRuleInput(PROPOSAL, true);
    expect(published).toMatchObject({ kind: "eligibility", program_code: "IIT-TEST", value: PROPOSAL.value, is_active: true });
    expect(toRuleInput(PROPOSAL, false)).toEqual({ ...published, is_active: false });
  });

  it("limite un responsable académique à son établissement", () => {
    expect(canManageRule("academic_iit", "IIT")).toBe(true);
    expect(canManageRule("academic_iit", "ISB")).toBe(false);
    expect(canManageRule("academic_iit", null)).toBe(false);
    expect(canManageRule("direction", null)).toBe(true);
    expect(canManageRule("candidate", "IIT")).toBe(false);
  });
});
