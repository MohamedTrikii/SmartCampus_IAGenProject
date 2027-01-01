"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";
import { login } from "@/lib/api";
import SocialLogin from "@/components/SocialLogin";
import { notifyAuthChanged } from "@/lib/useCurrentUser";
import { useNextPath } from "@/lib/useNextPath";

export default function ConnexionPage() {
  const router = useRouter();
  const { next, query } = useNextPath();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string>();
  const [loading, setLoading] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    setLoading(true);
    try {
      await login(email.trim(), password);
      notifyAuthChanged();
      router.push(next); // page demandée avant la connexion (?next=), sinon Mon espace
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="auth-card">
      <h1>Connexion</h1>
      <SocialLogin />
      <form onSubmit={onSubmit} className="stack">
        <label>
          Email
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email" />
        </label>
        <label>
          Mot de passe
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            autoComplete="current-password"
          />
        </label>
        {error && <p className="error">{error}</p>}
        <button type="submit" className="btn" disabled={loading}>
          {loading ? "Connexion…" : "Se connecter"}
        </button>
      </form>
      <p>
        <Link href="/mot-de-passe">Mot de passe oublié ?</Link>
      </p>
      <p className="muted">
        Pas encore de compte ? <Link href={`/inscription${query}`}>Créer un compte</Link>
      </p>
    </main>
  );
}
