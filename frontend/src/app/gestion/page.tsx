"use client";

import Link from "next/link";
import RoleGuard from "@/components/RoleGuard";
import { gestionPagesFor, pageFor } from "@/lib/navigation";
import { roleLabel } from "@/lib/roles";
import { useCurrentUser } from "@/lib/useCurrentUser";

/** Tableau de gestion du personnel (SA-100) : seulement les écrans permis par le rôle. */
export default function GestionPage() {
  const { user } = useCurrentUser();
  const pages = gestionPagesFor(user?.role);
  return (
    <RoleGuard audience={pageFor("/gestion")!.audience} path="/gestion">
      <main className="auth-card wide">
        <h1>Gestion</h1>
        {user && <p className="muted">Profil : {roleLabel(user.role)}</p>}
        <ul className="cards">
          {pages.map((p) => (
            <li key={p.href}>
              <Link href={p.href}>{p.label}</Link>
              {!p.ready && <span className="muted"> · en construction ({p.ticket})</span>}
            </li>
          ))}
        </ul>
        <p className="muted">Les décisions officielles (acceptation, refus, inscription) restent prises par une personne.</p>
      </main>
    </RoleGuard>
  );
}
