import { api } from "./api";

export type ProgramItem = {
  code: string;
  name: string;
  level: string;
  institution: { code: string; name: string };
};

export type StatusHistoryItem = {
  id: number;
  entity_type: string;
  entity_id: string;
  old_status: string | null;
  new_status: string;
  changed_by_id: string | null;
  actor_label: string;
  comment: string | null;
  changed_at: string;
};

export type ApplicationItem = {
  id: string;
  reference: string;
  candidate_id: string;
  candidate_name: string | null;
  candidate_email: string | null;
  program_id: number | null;
  program_code: string | null;
  program_name: string | null;
  institution_code: string | null;
  status: string;
  reviewer_comment: string | null;
  submitted_at: string | null;
  created_at: string;
};

export type ApplicationAttachmentItem = {
  id: number;
  doc_type: string;
  original_name: string;
  mime_type: string | null;
  size_bytes: number | null;
  uploaded_at: string;
};

export type EquivalenceCourseItem = {
  id: number;
  name: string;
  grade: string | null;
  max_grade: string | null;
  credits: string | null;
  hours: string | null;
  extracted: boolean;
};

export type EquivalenceReportItem = {
  id: string;
  equivalence_request_id: string;
  target_program_id: number;
  status: "a_examiner" | "valide" | "refuse";
  indicative_rate: string;
  course_matches: {
    target_course_code?: string | null;
    target_course_name: string;
    candidate_course_name?: string | null;
    score: number;
    status: string;
    justification: string;
  }[];
  missing_courses: {
    target_course_name: string;
    reason?: string;
  }[];
  summary: string;
  analysis_source: string;
  generated_by_model: string | null;
  decision_comment: string | null;
  reviewed_at: string | null;
  created_at: string;
  disclaimer: string;
};

export type EquivalenceItem = {
  id: string;
  reference: string;
  candidate_id: string;
  target_program_id: number | null;
  previous_institution: string;
  previous_diploma: string;
  academic_path: string | null;
  status: string;
  decision_comment: string | null;
  submitted_at: string | null;
  decided_at: string | null;
  created_at: string;
  courses: EquivalenceCourseItem[];
  reports: EquivalenceReportItem[];
};

export type CompetencyReportItem = {
  id: string;
  interview_session_id: string;
  candidate_id: string;
  program_id: number;
  program_code: string;
  program_name: string;
  application_id: string | null;
  total_score: string;
  max_score: string;
  percentage: string;
  level_assessment: string;
  question_evaluations: {
    question_index: number;
    dimension: string;
    prompt: string;
    candidate_answer: string;
    score: string | null;
    max_score: string;
    unreliable: boolean;
    unreliable_reason: string | null;
    feedback: string;
  }[];
  unreliable_count: number;
  strengths: string[];
  difficulties: string[];
  summary_for_teacher: string;
  evaluation_source: string;
  generated_by_model: string | null;
  disclaimer: string;
  created_at: string;
};

const ACADEMIC_DECISION_ROLES = new Set(["admin", "academic_iit", "academic_isb"]);

const APPLICATION_TARGETS_RESPONSABLE: Record<string, string[]> = {
  soumise: ["en_traitement"],
  en_traitement: ["complement_demande", "en_attente_qcm", "refusee"],
  acceptee: ["inscrit"],
};

const APPLICATION_TARGETS_INTERVIEWER: Record<string, string[]> = {
  entretien_planifie: ["acceptee", "refusee", "complement_demande"],
};

const EQUIVALENCE_TARGETS_RESPONSABLE: Record<string, string[]> = {
  soumise: ["en_traitement"],
  en_traitement: ["complement_demande", "acceptee", "refusee"],
};

export function allowedApplicationTargets(role: string | null | undefined, currentStatus: string): string[] {
  if (!role) return [];
  if (role === "interviewer") return APPLICATION_TARGETS_INTERVIEWER[currentStatus] ?? [];
  if (ACADEMIC_DECISION_ROLES.has(role)) return APPLICATION_TARGETS_RESPONSABLE[currentStatus] ?? [];
  return [];
}

export function allowedEquivalenceTargets(role: string | null | undefined, currentStatus: string): string[] {
  if (!role || !ACADEMIC_DECISION_ROLES.has(role)) return [];
  return EQUIVALENCE_TARGETS_RESPONSABLE[currentStatus] ?? [];
}

export function canDecideEquivalenceReport(role: string | null | undefined, reportStatus: string): boolean {
  return Boolean(role && ACADEMIC_DECISION_ROLES.has(role) && reportStatus === "a_examiner");
}

export function requiresDecisionComment(targetStatus: string): boolean {
  return targetStatus === "refusee" || targetStatus === "refuse";
}

function buildQuery(params: Record<string, string | number | undefined>): string {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== "") qs.set(k, String(v));
  }
  const s = qs.toString();
  return s ? `?${s}` : "";
}

export const fetchPrograms = () => api.get<ProgramItem[]>("/programs");

export const fetchApplications = (filters?: {
  status?: string;
  program_code?: string;
  limit?: number;
  offset?: number;
}) => api.get<ApplicationItem[]>(`/applications${buildQuery(filters ?? {})}`);

export const fetchApplicationHistory = (reference: string) =>
  api.get<StatusHistoryItem[]>(`/applications/${encodeURIComponent(reference)}/history`);

export const fetchApplicationAttachments = (reference: string) =>
  api.get<ApplicationAttachmentItem[]>(`/applications/${encodeURIComponent(reference)}/attachments`);

export const downloadApplicationAttachmentFile = (reference: string, attachmentId: number) =>
  api.file(`/applications/${encodeURIComponent(reference)}/attachments/${attachmentId}`);

export const changeApplicationStatus = (reference: string, status: string, comment?: string) =>
  api.post<ApplicationItem>(`/applications/${encodeURIComponent(reference)}/status`, {
    status,
    comment: comment?.trim() || null,
  });

export const fetchEquivalences = (filters?: {
  status?: string;
  program_code?: string;
  limit?: number;
  offset?: number;
}) => api.get<EquivalenceItem[]>(`/equivalences${buildQuery(filters ?? {})}`);

export const fetchEquivalenceHistory = (reference: string) =>
  api.get<StatusHistoryItem[]>(`/equivalences/${encodeURIComponent(reference)}/history`);

export const fetchEquivalenceReports = (reference: string) =>
  api.get<EquivalenceReportItem[]>(`/equivalences/${encodeURIComponent(reference)}/reports`);

export const generateEquivalenceReport = (reference: string) =>
  api.post<EquivalenceReportItem>(`/equivalences/${encodeURIComponent(reference)}/reports`);

export const decideEquivalenceReport = (
  reference: string,
  reportId: string,
  status: "valide" | "refuse",
  comment?: string,
  finalizeRequest = false,
) =>
  api.post<EquivalenceReportItem>(
    `/equivalences/${encodeURIComponent(reference)}/reports/${encodeURIComponent(reportId)}/decision`,
    {
      status,
      comment: comment?.trim() || null,
      finalize_request: finalizeRequest,
    },
  );

export const changeEquivalenceStatus = (reference: string, status: string, comment?: string) =>
  api.post<EquivalenceItem>(`/equivalences/${encodeURIComponent(reference)}/status`, {
    status,
    comment: comment?.trim() || null,
  });

export const fetchCompetencyReports = (filters?: {
  program_code?: string;
  has_unreliable?: string;
  limit?: number;
  offset?: number;
}) => api.get<CompetencyReportItem[]>(`/interviews/reports${buildQuery(filters ?? {})}`);
