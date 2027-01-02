// Mot de passe oublié et adresse email confirmée (SA-84).
import { useEffect, useRef, useState } from "react";
import { api } from "./api";

export const MIN_PASSWORD = 8;

export const askPasswordLink = (email: string) => api.post<{ detail: string }>("/auth/password/forgot", { email });
export const resetPassword = (token: string, password: string) =>
  api.post<void>("/auth/password/reset", { token, password });
export const askConfirmationLink = () => api.post<{ detail: string }>("/auth/email/send-link");
export const confirmEmail = (token: string) => api.post<void>("/auth/email/verify", { token });

/** Jeton du lien reçu par email : `#token=…` (jamais envoyé au serveur avec l'adresse de la page). */
export function linkToken(hash: string): string | null {
  return new URLSearchParams(hash.replace(/^#/, "")).get("token") || null;
}

export function passwordProblem(password: string, confirm: string): string | null {
  if (password.length < MIN_PASSWORD) return `Le mot de passe doit contenir au moins ${MIN_PASSWORD} caractères.`;
  if (password !== confirm) return "Les deux mots de passe ne correspondent pas.";
  return null;
}

/** Lit le jeton une seule fois puis le retire de la barre d'adresse. `undefined` : pas encore lu. */
export function useLinkToken(): string | null | undefined {
  const [token, setToken] = useState<string | null>();
  const done = useRef(false); // en dev, React lance les effets deux fois
  useEffect(() => {
    if (done.current) return;
    done.current = true;
    setToken(linkToken(window.location.hash));
    window.history.replaceState(null, "", window.location.pathname);
  }, []);
  return token;
}
