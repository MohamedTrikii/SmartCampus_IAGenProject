// Rôles de l'application (SA-100) : mêmes valeurs que UserRole côté backend (backend/app/db/models.py).
// Le frontend s'en sert pour le menu et les gardes de page ; le contrôle qui fait foi reste celui du backend.

export const ROLES = ["candidate", "academic_iit", "academic_isb", "interviewer", "direction", "admin"] as const;
export type Role = (typeof ROLES)[number];

export const ROLE_LABELS: Record<Role, string> = {
  candidate: "Candidat",
  academic_iit: "Responsable académique IIT",
  academic_isb: "Responsable académique ISB",
  interviewer: "Responsable entretien",
  direction: "Direction",
  admin: "Administrateur",
};

/** Groupes de rôles, alignés sur les contrôles des routes du backend. */
export const ROLE_GROUPS = {
  /** démarches du candidat : préinscription, rendez-vous (routes_applications, routes_appointments) */
  candidate: ["candidate"],
  /** tout le personnel : accès au tableau de gestion */
  staff: ["academic_iit", "academic_isb", "interviewer", "direction", "admin"],
  /** documents officiels : dépôt et suivi (routes_documents) */
  documents: ["admin"],
  /** avis des candidats sur les réponses du chat (routes_feedback) */
  feedback: ["admin"],
  /** catalogue : consultation et corrections (routes_catalog EDITORS, routes_admin Viewer) */
  catalogue: ["admin", "academic_iit", "academic_isb", "direction"],
  /** dossiers des candidats : équivalences, entretiens, préinscriptions */
  dossiers: ["admin", "academic_iit", "academic_isb", "interviewer", "direction"],
} as const satisfies Record<string, readonly Role[]>;

export function roleLabel(role: string): string {
  return ROLE_LABELS[role as Role] ?? role;
}

export const isStaff = (role?: string | null) => !!role && (ROLE_GROUPS.staff as readonly string[]).includes(role);
