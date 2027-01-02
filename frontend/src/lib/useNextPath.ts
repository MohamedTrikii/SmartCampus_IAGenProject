"use client";

import { useEffect, useState } from "react";
import { safeNext } from "./navigation";

/**
 * Page où revenir après connexion ou inscription (?next=…, contrôlée par safeNext) (SA-100).
 * Lue après le montage : évite useSearchParams, qui imposerait un <Suspense> au rendu statique.
 */
export function useNextPath(): { next: string; query: string } {
  const [raw, setRaw] = useState<string | null>(null);
  useEffect(() => setRaw(new URLSearchParams(window.location.search).get("next")), []);
  const next = safeNext(raw);
  return { next, query: raw && next === raw ? `?next=${encodeURIComponent(next)}` : "" };
}
