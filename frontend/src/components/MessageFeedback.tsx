"use client";

import { useState } from "react";
import { ApiError, Feedback, sendFeedback } from "@/lib/api";
import { nextFeedback } from "@/lib/feedback";

const CHOICES: { value: Feedback; icon: string; label: string }[] = [
  { value: "up", icon: "👍", label: "Réponse utile" },
  { value: "down", icon: "👎", label: "Réponse fausse ou inutile" },
];

/** 👍 / 👎 sous une réponse du chat (SA-58). */
export default function MessageFeedback({ messageId, value, onChange }: {
  messageId: string;
  value?: Feedback | null;
  onChange: (value: Feedback | null) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string>();

  async function choose(clicked: Feedback) {
    const next = nextFeedback(value, clicked);
    setBusy(true);
    setNote(undefined);
    try {
      await sendFeedback(messageId, next);
      onChange(next);
      setNote(next ? "Merci ! L'équipe pourra relire votre question et cette réponse." : "Avis retiré.");
    } catch (e) {
      setNote(e instanceof ApiError && e.status === 0 ? e.message : "Avis non enregistré, réessayez.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="feedback" dir="ltr">
      {CHOICES.map((c) => (
        <button
          key={c.value}
          type="button"
          aria-label={c.label}
          title={c.label}
          aria-pressed={value === c.value}
          disabled={busy}
          onClick={() => choose(c.value)}
        >
          {c.icon}
        </button>
      ))}
      <span role="status">{note}</span>
    </div>
  );
}
