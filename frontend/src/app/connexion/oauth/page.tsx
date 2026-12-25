"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { completeOAuth } from "@/lib/api";
import { oauthReturn } from "@/lib/resume";
import { notifyAuthChanged } from "@/lib/useCurrentUser";

/** Retour de Google / Microsoft / Facebook / LinkedIn (SA-82) : le backend redirige ici avec #token=… ou #error=… */
export default function OAuthCallbackPage() {
  const router = useRouter();
  const [error, setError] = useState<string>();
  const done = useRef(false); // en dev, React lance les effets deux fois : le fragment ne se lit qu'une fois

  useEffect(() => {
    if (done.current) return;
    done.current = true;
    const result = completeOAuth(window.location.hash);
    window.history.replaceState(null, "", "/connexion/oauth"); // le jeton ne reste pas dans l'historique
    if (result.ok) {
      notifyAuthChanged();
      router.replace(oauthReturn.take()); // page demandée avant la connexion (SA-84), sinon Mon espace
    } else {
      setError(result.message);
    }
  }, [router]);

  return (
    <main className="auth-card">
      <h1>Connexion</h1>
      {error ? (
        <>
          <p className="error">{error}</p>
          <Link href="/connexion" className="btn">
            Retour à la connexion
          </Link>
        </>
      ) : (
        <p className="muted">Connexion en cours…</p>
      )}
    </main>
  );
}
