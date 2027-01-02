"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AppNotification, fetchNotifications, forScreen, markNotificationsRead } from "@/lib/notifications";

const SHOWN = 5;

/** Étapes du dossier, relances et rappels de rendez-vous : les mêmes messages que par email. */
export default function MesNotifications() {
  const [items, setItems] = useState<AppNotification[]>([]);
  const [all, setAll] = useState(false);
  const [error, setError] = useState<string>();

  useEffect(() => {
    fetchNotifications()
      .then(setItems)
      .catch((e: Error) => setError(e.message));
  }, []);

  const unread = items.filter((n) => !n.read_at).length;
  const markRead = () =>
    markNotificationsRead()
      .then(() => setItems((list) => list.map((n) => ({ ...n, read_at: n.read_at ?? new Date().toISOString() }))))
      .catch((e: Error) => setError(e.message));

  if (items.length === 0 && !error) return null;
  return (
    <section aria-label="Notifications">
      <h2>Notifications{unread > 0 && ` (${unread} ${unread > 1 ? "nouvelles" : "nouvelle"})`}</h2>
      {error && <p className="error" role="alert">{error}</p>}
      <ul className="notifications">
        {items.slice(0, all ? undefined : SHOWN).map((n) => {
          const { text, path } = forScreen(n.body);
          return (
            <li key={n.id}>
              <details className={n.read_at ? undefined : "unread"}>
                <summary>
                  {n.subject} <span className="muted">· {new Date(n.scheduled_for).toLocaleDateString("fr-FR")}</span>
                </summary>
                <p>{text}</p>
                {path && path !== "/mon-espace" && <Link href={path}>Ouvrir</Link>}
              </details>
            </li>
          );
        })}
      </ul>
      {items.length > SHOWN && !all && (
        <button type="button" className="link" onClick={() => setAll(true)}>Voir les {items.length} notifications</button>
      )}
      {unread > 0 && <button type="button" className="link" onClick={markRead}>Tout marquer comme lu</button>}
    </section>
  );
}
