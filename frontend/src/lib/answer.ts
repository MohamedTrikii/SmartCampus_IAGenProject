// Présentation des réponses de l'assistant : sources des documents officiels citées [n] (SA-100).
import type { ChatMessage, ChatSource } from "./api";

/** « Guide des inscriptions — p. 4, Calendrier (version 2026) » */
export function sourceLabel(source: ChatSource): string {
  const details = [source.page != null ? `p. ${source.page}` : null, source.section || null].filter(Boolean);
  let label = source.titre;
  if (details.length) label += ` — ${details.join(", ")}`;
  if (source.version) label += ` (version ${source.version})`;
  return label;
}

/** Adresse officielle de la source (à la bonne page pour un PDF), ou null s'il n'y a rien à ouvrir. */
export function sourceHref(source: ChatSource): string | null {
  if (!source.url || !/^https?:\/\//i.test(source.url)) return null;
  const isPdf = /\.pdf$/i.test(source.url);
  return isPdf && source.page ? `${source.url}#page=${source.page}` : source.url;
}

/**
 * Le serveur ne garde ni les sources (SA-100) ni la démarche qui demandait un compte (SA-84) avec les messages :
 * en rouvrant une discussion, on reprend celles gardées sur cet appareil pour le même message (même rang, même
 * rôle, même texte).
 */
export function keepSources(server: ChatMessage[], cached: ChatMessage[] | undefined): ChatMessage[] {
  if (!cached?.length) return server;
  return server.map((m, i) => {
    const local = cached[i];
    if (!local || local.role !== m.role || local.content !== m.content) return m;
    const kept = { ...m };
    if (!m.sources && local.sources?.length) kept.sources = local.sources;
    if (!m.loginRequired && local.loginRequired) kept.loginRequired = local.loginRequired;
    if (!m.pendingAction && local.pendingAction) kept.pendingAction = local.pendingAction;
    return kept;
  });
}

/** Mots envoyés par les boutons : le backend les reconnaît comme un « oui » / « non » (app/agent/security.py). */
export const CONFIRM_WORD = "Confirmer";
export const CANCEL_WORD = "Annuler";

/**
 * Boutons Confirmer / Annuler (SA-83) : seulement sous la DERNIÈRE réponse, si elle propose une action encore
 * valable. Après un autre message, le backend a déjà abandonné l'action : plus de boutons.
 */
export function actionState(messages: ChatMessage[], index: number, now = Date.now()): "actionable" | "expired" | null {
  const message = messages[index];
  if (message?.role !== "assistant" || !message.pendingAction || index !== messages.length - 1) return null;
  const expires = Date.parse(message.pendingAction.expiresAt);
  return Number.isFinite(expires) && now < expires ? "actionable" : "expired";
}
