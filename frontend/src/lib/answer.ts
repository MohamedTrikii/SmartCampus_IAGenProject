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
    return kept;
  });
}
