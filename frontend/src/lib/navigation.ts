// Pages de l'application et menu selon le rôle (SA-100).
// Pour ajouter une page : une entrée ici, puis le fichier src/app/<chemin>/page.tsx (voir docs/frontend.md).
import type { Role } from "./roles";
import { ROLE_GROUPS } from "./roles";

/** Qui voit la page : tout le monde, toute personne connectée, ou une liste de rôles. */
export type Audience = "public" | "signed-in" | readonly Role[];

export type PageInfo = {
  href: string;
  label: string;
  audience: Audience;
  /** zone du menu : parcours candidat ou tableau de gestion du personnel */
  area: "candidat" | "gestion";
  /** ticket et responsable : affichés tant que la page n'est pas construite */
  ticket?: string;
  owner?: string;
  /** false = page d'attente (« en construction ») */
  ready: boolean;
  /** affichée dans le menu du haut */
  inMenu: boolean;
};

export const PAGES: readonly PageInfo[] = [
  { href: "/", label: "Discuter", audience: "public", area: "candidat", ready: true, inMenu: true },
  { href: "/formations", label: "Formations", audience: "public", area: "candidat", ticket: "SA-86", owner: "Yassine Koubaa", ready: true, inMenu: true },
  { href: "/orientation", label: "Orientation", audience: "public", area: "candidat", ticket: "SA-87", owner: "Mohamed TRIKI", ready: true, inMenu: true },
  { href: "/preinscription", label: "Préinscription", audience: ROLE_GROUPS.candidate, area: "candidat", ticket: "SA-89", owner: "Yassine Koubaa", ready: true, inMenu: true },
  { href: "/qcm", label: "QCM", audience: ROLE_GROUPS.candidate, area: "candidat", ready: true, inMenu: true },
  { href: "/rendez-vous", label: "Rendez-vous", audience: ROLE_GROUPS.candidate, area: "candidat", ticket: "SA-90", owner: "Yassine Koubaa", ready: true, inMenu: true },
  { href: "/mon-espace", label: "Mon espace", audience: "signed-in", area: "candidat", ready: true, inMenu: false },
  { href: "/gestion", label: "Gestion", audience: ROLE_GROUPS.staff, area: "gestion", ready: true, inMenu: true },
  { href: "/gestion/documents", label: "Documents officiels", audience: ROLE_GROUPS.documents, area: "gestion", ticket: "SA-93, SA-94", owner: "Skandar Soussi", ready: true, inMenu: false },
  { href: "/gestion/catalogue", label: "Catalogue et tarifs", audience: ROLE_GROUPS.catalogue, area: "gestion", ticket: "SA-96", owner: "Ibrahim Ben Abdallah", ready: true, inMenu: false },
  { href: "/gestion/regles", label: "Règles d'orientation", audience: ROLE_GROUPS.catalogue, area: "gestion", ticket: "SA-87", owner: "Mohamed TRIKI", ready: true, inMenu: false },
  { href: "/gestion/dossiers", label: "Dossiers des candidats", audience: ROLE_GROUPS.dossiers, area: "gestion", ticket: "SA-97", owner: "Ibrahim Ben Abdallah", ready: true, inMenu: false },
  { href: "/gestion/avis", label: "Avis sur le chat", audience: ROLE_GROUPS.feedback, area: "gestion", ticket: "SA-58", owner: "Mohamed TRIKI", ready: true, inMenu: false },
];

/** La personne (rôle, ou null si visiteur sans compte) peut-elle voir cette page ? */
export function canSee(audience: Audience, role: string | null | undefined): boolean {
  if (audience === "public") return true;
  if (!role) return false;
  if (audience === "signed-in") return true;
  return (audience as readonly string[]).includes(role);
}

export function pageFor(href: string): PageInfo | undefined {
  return PAGES.find((p) => p.href === href);
}

/** Liens du menu du haut pour ce rôle. */
export function menuFor(role: string | null | undefined): PageInfo[] {
  return PAGES.filter((p) => p.inMenu && canSee(p.audience, role));
}

/** Pages du tableau de gestion accessibles à ce rôle. */
export function gestionPagesFor(role: string | null | undefined): PageInfo[] {
  return PAGES.filter((p) => p.area === "gestion" && p.href !== "/gestion" && canSee(p.audience, role));
}

/** Lien du menu à surligner : la page elle-même ou une de ses sous-pages (« / » seulement pour l'accueil). */
export function isActive(href: string, pathname: string | null): boolean {
  if (!pathname) return false;
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

/** Page où revenir après la connexion : seulement un chemin interne (« /… »), jamais un autre site. */
export function safeNext(next: string | null | undefined, fallback = "/mon-espace"): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.includes("\\")) return fallback;
  return next;
}

/** Lien vers la connexion qui ramène ensuite à `path`. */
export function loginHref(path: string): string {
  return `/connexion?next=${encodeURIComponent(path)}`;
}
