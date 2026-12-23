"use client";

import { useEffect, useState } from "react";
import { listOAuthProviders, OAuthProvider, oauthStartUrl } from "@/lib/api";

/** Boutons « Continuer avec … » : seuls les fournisseurs configurés dans le .env du backend apparaissent. */
export default function SocialLogin() {
  const [providers, setProviders] = useState<OAuthProvider[]>([]);
  const [pending, setPending] = useState<string>();

  useEffect(() => {
    listOAuthProviders()
      .then(setProviders)
      .catch(() => setProviders([])); // backend injoignable : le formulaire classique reste disponible
  }, []);

  if (!providers.length) return null;

  async function go(provider: string) {
    setPending(provider);
    window.location.assign(await oauthStartUrl(provider));
  }

  return (
    <div className="social">
      {providers.map((p) => (
        <button key={p.name} type="button" className={`social-btn ${p.name}`} disabled={!!pending}
                onClick={() => go(p.name)}>
          {pending === p.name ? "Redirection…" : `Continuer avec ${p.label}`}
        </button>
      ))}
      <p className="separator">
        <span>ou avec votre email</span>
      </p>
    </div>
  );
}
