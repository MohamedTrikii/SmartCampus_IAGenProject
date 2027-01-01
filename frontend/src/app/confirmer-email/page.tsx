"use client";

import Link from "next/link";
import { useState } from "react";
import { confirmEmail, useLinkToken } from "@/lib/account";
import { ApiError } from "@/lib/api";
import { notifyAuthChanged } from "@/lib/useCurrentUser";

/** La confirmation demande un clic : certaines messageries ouvrent seules les liens pour les analyser. */
export default function ConfirmerEmailPage() {
  const token = useLinkToken();
  const [state, setState] = useState<"ask" | "done" | "invalid">("ask");
  const [error, setError] = useState<string>();
  const [loading, setLoading] = useState(false);

  async function confirm() {
    if (!token) return;
    setError(undefined);
    setLoading(true);
    try {
      await confirmEmail(token);
      notifyAuthChanged();
      setState("done");
    } catch (err) {
      if (err instanceof ApiError && err.code === "LINK_INVALID") setState("invalid");
      else setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="auth-card">
      <h1>Confirmer mon adresse email</h1>
      {state === "done" ? (
        <>
          <p role="status">Merci, votre adresse est confirmée. Vous recevrez les nouvelles de votre dossier par email.</p>
          <Link href="/mon-espace" className="btn">Aller à Mon espace</Link>
        </>
      ) : token === null || state === "invalid" ? (
        <>
          <p className="error" role="alert">Ce lien a expiré ou n&apos;est plus valable.</p>
          <p>Connectez-vous, puis demandez un nouveau lien dans <Link href="/mon-espace">Mon espace</Link>.</p>
        </>
      ) : (
        <>
          <p>Confirmez seulement si vous avez créé vous-même un compte SmartCampus avec cette adresse.</p>
          {error && <p className="error" role="alert">{error}</p>}
          <button type="button" className="btn" onClick={confirm} disabled={loading || !token}>
            {loading ? "Confirmation…" : "Confirmer mon adresse"}
          </button>
        </>
      )}
    </main>
  );
}
