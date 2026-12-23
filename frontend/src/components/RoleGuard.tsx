"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { ReactNode, useEffect } from "react";
import { Audience, canSee, loginHref } from "@/lib/navigation";
import { ROLE_LABELS, Role } from "@/lib/roles";
import { useCurrentUser } from "@/lib/useCurrentUser";

/**
 * Garde de page (SA-100) : visiteur → page de connexion puis retour ici ; mauvais rôle → message.
 * Confort d'affichage seulement : chaque route du backend vérifie elle-même le jeton et le rôle.
 */
export default function RoleGuard({ audience, path, children }: { audience: Audience; path: string; children: ReactNode }) {
  const { user, loading } = useCurrentUser();
  const router = useRouter();
  const needsLogin = audience !== "public" && !loading && !user;

  useEffect(() => {
    if (needsLogin) router.replace(loginHref(path));
  }, [needsLogin, path, router]);

  if (audience === "public") return <>{children}</>;
  if (loading || !user) return <main className="auth-card muted">Chargement…</main>;
  if (!canSee(audience, user.role)) {
    const allowed = audience === "signed-in" ? [] : audience.map((r: Role) => ROLE_LABELS[r]);
    return (
      <main className="auth-card wide">
        <h1>Accès réservé</h1>
        <p>Cette page est réservée aux profils : {allowed.join(", ")}.</p>
        <p className="muted">
          <Link href="/">Retour à l&apos;accueil</Link>
        </p>
      </main>
    );
  }
  return <>{children}</>;
}
