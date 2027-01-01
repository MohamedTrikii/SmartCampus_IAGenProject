"use client";

import { useState } from "react";
import { askConfirmationLink } from "@/lib/account";

/** Affiché tant que l'adresse n'est pas confirmée : aucun email de suivi ne part avant. */
export default function EmailAConfirmer({ email }: { email: string }) {
  const [message, setMessage] = useState<string>();
  const [error, setError] = useState<string>();
  const [loading, setLoading] = useState(false);

  const resend = () => {
    setError(undefined);
    setLoading(true);
    askConfirmationLink()
      .then((r) => setMessage(r.detail))
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoading(false));
  };

  return (
    <section className="notice" aria-label="Adresse email à confirmer">
      <p>
        <strong>Confirmez votre adresse.</strong> Ouvrez le lien envoyé à {email} pour recevoir les nouvelles de votre
        dossier par email. En attendant, elles s&apos;affichent ici.
      </p>
      {message ? (
        <p role="status">{message}</p>
      ) : (
        <button type="button" className="link-inline" onClick={resend} disabled={loading}>Renvoyer le lien</button>
      )}
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
