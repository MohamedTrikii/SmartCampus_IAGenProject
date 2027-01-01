"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import MesPreinscriptions from "@/components/MesPreinscriptions";
import MesNotifications from "@/components/MesNotifications";
import EmailAConfirmer from "@/components/EmailAConfirmer";
import { Conversation, listConversations } from "@/lib/api";
import { loginHref } from "@/lib/navigation";
import { roleLabel } from "@/lib/roles";
import { useCurrentUser } from "@/lib/useCurrentUser";

export default function MonEspacePage() {
  const { user, loading } = useCurrentUser();
  const router = useRouter();
  const [conversations, setConversations] = useState<Conversation[] | null>(null);
  const [error, setError] = useState<string>();

  useEffect(() => {
    if (!loading && !user) router.replace(loginHref("/mon-espace"));
  }, [loading, user, router]);

  useEffect(() => {
    if (!user) return;
    listConversations()
      .then(setConversations)
      .catch((e: Error) => setError(e.message));
  }, [user]);

  if (loading || !user) return <main className="auth-card">Chargement…</main>;

  return (
    <main className="auth-card wide">
      <h1>Bonjour {user.full_name}</h1>
      <dl className="profile">
        <dt>Email</dt>
        <dd>{user.email}</dd>
        <dt>Rôle</dt>
        <dd>{roleLabel(user.role)}</dd>
        <dt>Membre depuis</dt>
        <dd>{new Date(user.created_at).toLocaleDateString("fr-FR")}</dd>
      </dl>

      {user.email_to_confirm && <EmailAConfirmer email={user.email} />}
      <MesNotifications />

      {user.role === "candidate" && (
        <>
          <MesPreinscriptions />
          <p>
            <Link href="/qcm">Mes QCM</Link> · <Link href="/rendez-vous">Mes rendez-vous</Link>
          </p>
        </>
      )}

      <h2>Mes conversations</h2>
      {error && <p className="error">{error}</p>}
      {conversations === null && !error && <p className="muted">Chargement…</p>}
      {conversations?.length === 0 && <p className="muted">Aucune conversation pour l&apos;instant.</p>}
      {conversations && conversations.length > 0 && (
        <ul className="conversations">
          {conversations.map((c) => (
            <li key={c.id}>
              <Link href={`/?c=${c.id}`} dir="auto">
                {c.title ?? "Conversation"}
              </Link>
              <span className="muted"> · {new Date(c.updated_at).toLocaleString("fr-FR")}</span>
            </li>
          ))}
        </ul>
      )}

      <Link href="/" className="btn">
        Nouvelle conversation
      </Link>
    </main>
  );
}
