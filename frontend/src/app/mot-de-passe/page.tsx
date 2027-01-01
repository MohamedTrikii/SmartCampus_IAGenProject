"use client";

import Link from "next/link";
import { FormEvent, useState } from "react";
import { askPasswordLink } from "@/lib/account";

export default function MotDePasseOubliePage() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string>();
  const [loading, setLoading] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    setLoading(true);
    try {
      await askPasswordLink(email.trim());
      setSent(true);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="auth-card">
      <h1>Mot de passe oublié</h1>
      {sent ? (
        <p role="status">
          Si un compte existe avec l&apos;adresse <strong>{email.trim()}</strong>, un lien vient d&apos;être envoyé. Il
          est valable 30 minutes. Pensez à regarder dans les courriers indésirables.
        </p>
      ) : (
        <form onSubmit={onSubmit} className="stack">
          <p className="muted">Indiquez l&apos;email de votre compte : vous recevrez un lien pour choisir un nouveau mot de passe.</p>
          <label>
            Email
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email" />
          </label>
          {error && <p className="error" role="alert">{error}</p>}
          <button type="submit" className="btn" disabled={loading}>
            {loading ? "Envoi…" : "Recevoir le lien"}
          </button>
        </form>
      )}
      <p>
        <Link href="/connexion">Retour à la connexion</Link>
      </p>
    </main>
  );
}
