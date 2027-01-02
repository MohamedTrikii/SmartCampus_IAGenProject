"use client";

import Link from "next/link";
import RoleGuard from "./RoleGuard";
import { pageFor } from "@/lib/navigation";

/**
 * Page d'attente d'un écran du Sprint 3 (SA-100) : la route, le menu et la garde existent déjà ;
 * le responsable remplace ce composant par le vrai écran et passe `ready: true` dans lib/navigation.ts.
 */
export default function PageEnConstruction({ href }: { href: string }) {
  const page = pageFor(href);
  if (!page) throw new Error(`Page inconnue dans lib/navigation.ts : ${href}`);
  return (
    <RoleGuard audience={page.audience} path={page.href}>
      <main className="auth-card wide">
        <h1>{page.label}</h1>
        <p className="notice">Écran en construction.</p>
        {page.ticket && (
          <p className="muted">
            Ticket {page.ticket}
            {page.owner ? ` · responsable : ${page.owner}` : ""}
          </p>
        )}
        <p>
          En attendant, posez votre question dans le <Link href="/">chat</Link>.
        </p>
      </main>
    </RoleGuard>
  );
}
