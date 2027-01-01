import type { ProgramCourse } from "./api";

export const CATALOG_VIEWER_ROLES = new Set(["admin", "academic_iit", "academic_isb", "direction"]);

const SCOPE_BY_ROLE: Record<string, string> = {
  academic_iit: "IIT",
  academic_isb: "ISB",
};

export type CourseDraft = {
  code: string;
  name: string;
  semester: string;
  credits: string;
  hours: string;
  is_required: boolean;
  competenciesText: string;
  description: string;
};

export function canAccessCatalogAdmin(role?: string | null): boolean {
  return Boolean(role && CATALOG_VIEWER_ROLES.has(role));
}

export function canTriggerSync(role?: string | null): boolean {
  return role === "admin";
}

export function canEditProgramCourses(role?: string | null, institutionCode?: string | null): boolean {
  if (!role || !institutionCode) return false;
  if (role === "admin") return true;
  const scoped = SCOPE_BY_ROLE[role];
  return Boolean(scoped && scoped === institutionCode.toUpperCase());
}

export function emptyCourseDraft(): CourseDraft {
  return {
    code: "",
    name: "",
    semester: "",
    credits: "",
    hours: "",
    is_required: true,
    competenciesText: "",
    description: "",
  };
}

export function toCourseDraft(course: ProgramCourse): CourseDraft {
  return {
    code: course.code ?? "",
    name: course.name,
    semester: course.semester ?? "",
    credits: course.credits ?? "",
    hours: course.hours ?? "",
    is_required: course.is_required,
    competenciesText: (course.competencies ?? []).join("\n"),
    description: course.description ?? "",
  };
}

export function buildProgramCoursesPayload(drafts: CourseDraft[]): Omit<ProgramCourse, "id">[] {
  return drafts.map((draft, index) => {
    const name = draft.name.trim();
    if (!name) {
      throw new Error(`La matière #${index + 1} doit avoir un intitulé.`);
    }
    const credits = draft.credits.trim();
    if (credits && (Number.isNaN(Number(credits)) || Number(credits) <= 0)) {
      throw new Error(`Les crédits de « ${name} » doivent être strictement positifs.`);
    }
    const hours = draft.hours.trim();
    if (hours && (Number.isNaN(Number(hours)) || Number(hours) <= 0)) {
      throw new Error(`Le volume horaire de « ${name} » doit être strictement positif.`);
    }
    return {
      code: draft.code.trim() || null,
      name,
      semester: draft.semester.trim() || null,
      description: draft.description.trim() || null,
      competencies: draft.competenciesText
        .split("\n")
        .map((c) => c.trim())
        .filter(Boolean),
      credits: credits || null,
      hours: hours || null,
      is_required: draft.is_required,
      position: index,
    };
  });
}
