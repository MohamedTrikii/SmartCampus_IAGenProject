"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { logout } from "@/lib/api";
import { isActive, menuFor } from "@/lib/navigation";
import { notifyAuthChanged, useCurrentUser } from "@/lib/useCurrentUser";

export default function Header() {
  const { user, loading } = useCurrentUser();
  const router = useRouter();
  const pathname = usePathname();
  // menu selon le rôle (SA-100) : un visiteur voit seulement les pages publiques
  const menu = loading ? [] : menuFor(user?.role);

  // mobile : tout le menu est derrière un seul bouton, l'en-tête reste sur une ligne
  const [open, setOpen] = useState(false);
  useEffect(() => setOpen(false), [pathname]);

  const onLogout = () => {
    setOpen(false);
    logout();
    notifyAuthChanged();
    router.push("/");
  };

  return (
    <nav className={open ? "topbar open" : "topbar"} onKeyDown={(e) => e.key === "Escape" && setOpen(false)}>
      <Link href="/" className="brand" onClick={() => setOpen(false)}>
        SmartCampus AI
      </Link>
      <button type="button" className="menu-toggle" aria-expanded={open} aria-controls="menu" onClick={() => setOpen(!open)}>
        {open ? "Fermer" : "Menu"}
      </button>
      <div className="main-nav" id="menu">
        {menu.map((p) => (
          <Link key={p.href} href={p.href} className={isActive(p.href, pathname) ? "active" : undefined}
            onClick={() => setOpen(false)}>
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
