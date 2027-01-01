"use client";

import Link from "next/link";
import { FormEvent, useState } from "react";
import { MIN_PASSWORD, passwordProblem, resetPassword, useLinkToken } from "@/lib/account";
import { ApiError, auth } from "@/lib/api";
import { notifyAuthChanged } from "@/lib/useCurrentUser";

export default function NouveauMotDePassePage() {
  const token = useLinkToken();
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [state, setState] = useState<"form" | "done" | "invalid">("form");
  const [error, setError] = useState<string>();
  const [loading, setLoading] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const problem = passwordProblem(password, confirm);
    setError(problem ?? undefined);
    if (problem || !token) return;
    setLoading(true);
    try {
      await resetPassword(token, password);
      auth.clear(); // l'ancienne connexion de ce navigateur n'est plus acceptée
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
      <h1>Nouveau mot de passe</h1>
      {state === "done" ? (
        <>
          <p role="status">Votre mot de passe est changé. Les autres appareils ont été déconnectés.</p>
          <Link href="/connexion" className="btn">Se connecter</Link>
        </>
      ) : token === null || state === "invalid" ? (
        <>
          <p className="error" role="alert">Ce lien a expiré ou a déjà servi.</p>
          <Link href="/mot-de-passe" className="btn">Demander un nouveau lien</Link>
        </>
      ) : (
        <form onSubmit={onSubmit} className="stack">
          <label>
            Nouveau mot de passe ({MIN_PASSWORD} caractères minimum)
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required
              maxLength={72} autoComplete="new-password" />
          </label>
          <label>
            Confirmer le mot de passe
            <input type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)} required
              maxLength={72} autoComplete="new-password" />
          </label>
          {error && <p className="error" role="alert">{error}</p>}
          <button type="submit" className="btn" disabled={loading || !token}>
            {loading ? "Enregistrement…" : "Changer le mot de passe"}
          </button>
        </form>
      )}
    </main>
  );
}
