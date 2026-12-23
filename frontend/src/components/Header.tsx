"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { logout } from "@/lib/api";
import { isActive, menuFor } from "@/lib/navigation";
import { notifyAuthChanged, useCurrentUser } from "@/lib/useCurrentUser";

export default function Header() {
  const { user, loading } = useCurrentUser();
  const router = useRouter();
  const pathname = usePathname();
  // menu selon le rôle (SA-100) : un visiteur voit seulement les pages publiques
  const menu = loading ? [] : menuFor(user?.role);

  const onLogout = () => {
    logout();
    notifyAuthChanged();
    router.push("/");
  };

  return (
    <nav className="topbar">
      <Link href="/" className="brand">
        SmartCampus AI
      </Link>
      <div className="main-nav">
        {menu.map((p) => (
          <Link key={p.href} href={p.href} className={isActive(p.href, pathname) ? "active" : undefined}>
            {p.label}
          </Link>
        ))}
      </div>
      <div className="nav-actions">
        {loading ? null : user ? (
          <>
            <Link href="/mon-espace">{user.full_name}</Link>
            <button className="link" onClick={onLogout}>
              Déconnexion
            </button>
          </>
        ) : (
          <>
            <Link href="/connexion">Se connecter</Link>
            <Link href="/inscription" className="btn">
              Créer un compte
            </Link>
          </>
        )}
      </div>
    </nav>
  );
}
