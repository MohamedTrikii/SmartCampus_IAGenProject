// Client API unique : toutes les requêtes du frontend passent par ici (règle n°1 de l'architecture).
// Le frontend ne parle qu'au backend /api/v1 : jamais au LLM ni à la base.
import { chatHistory } from "./chatHistory";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";
const SESSION_KEY = "smartcampus_session_id";
const TOKEN_KEY = "smartcampus_token";

/** Passage d'un document officiel cité [n] dans une réponse du chat (SA-100). */
export type ChatSource = {
  ref: number;
  document_id: string;
  titre: string;
  version?: string | null;
  page?: number | null;
  section?: string | null;
  /** page ou PDF du site officiel ; absent pour un PDF déposé par l'administration */
  url?: string | null;
};
/** avis du candidat sur une réponse */
export type Feedback = "up" | "down";
export type ChatReply = {
  conversation_id: string;
  message_id?: string;
  reply: string;
  language: string;
  sources?: ChatSource[];
  /** démarche qui demande un compte (SA-84) : présente seulement pour un visiteur sans compte */
  login_required?: string | null;
  /** action proposée par l'agent, en attente de confirmation (SA-63) : la réponse est la question posée */
  pending_action?: { name: string; expires_at: string } | null;
};
/** « audio » : texte dicté, relu par le candidat avant l'envoi. */
export type InputMode = "text" | "audio";
export type ChatMessage = {
  id?: string;
  role: "user" | "assistant";
  content: string;
  language?: string | null;
  sources?: ChatSource[];
  /** gardé sur l'appareil (SA-84) : le serveur ne l'enregistre pas avec le message */
  loginRequired?: string;
  /** gardé sur l'appareil (SA-83) : action à confirmer avant cette date (ISO 8601) */
  pendingAction?: { name: string; expiresAt: string };
  feedback?: Feedback | null;
};
export type Conversation = {
  id: string;
  title: string | null;
  detected_language: string | null;
  created_at: string;
  updated_at: string;
};
export type User = {
  id: string;
  email: string;
  full_name: string;
  role: string;
  created_at: string;
  /** adresse pas encore confirmée, alors que l'envoi d'emails est activé (SA-84) */
  email_to_confirm?: boolean;
};

export class ApiError extends Error {
  constructor(message: string, public status: number, public code?: string) {
    super(message);
  }
}

type ErrorBody = {
  detail?: unknown;
  code?: string;
  errors?: { field?: string; message?: string }[];
};

const FIELD_LABELS: Record<string, string> = {
  email: "Email",
  password: "Mot de passe",
  full_name: "Nom complet",
  message: "Message",
};

/** Message lisible à partir du format d'erreur du backend {detail, code, errors} (y compris les 422). */
export function formatError(body: ErrorBody, status: number): string {
  if (status === 422 && Array.isArray(body.errors) && body.errors.length) {
    return body.errors
      .map((e) => {
        const field = e.field?.split(".").pop() ?? "champ";
        return `${FIELD_LABELS[field] ?? field} : ${e.message ?? "invalide"}`;
      })
      .join(" · ");
  }
  if (typeof body.detail === "string") return body.detail;
  if (Array.isArray(body.detail)) {
    // ancien format FastAPI : [{loc, msg}]
    return body.detail
      .map((d: { loc?: string[]; msg?: string }) => `${d.loc?.slice(-1)[0] ?? "champ"} : ${d.msg ?? "invalide"}`)
      .join(" · ");
  }
  if (status === 0) return "Serveur injoignable : vérifiez que le backend est démarré.";
  return `Erreur ${status}`;
}

// --- jeton JWT ---------------------------------------------------------------
export const auth = {
  getToken: () => (typeof window === "undefined" ? null : window.localStorage.getItem(TOKEN_KEY)),
  setToken: (t: string) => window.localStorage.setItem(TOKEN_KEY, t),
  clear: () => window.localStorage.removeItem(TOKEN_KEY),
};

async function send(path: string, init: RequestInit, withAuth: boolean): Promise<Response> {
  const headers: Record<string, string> = { ...(init.headers as Record<string, string>) };
  // formulaires : le navigateur écrit lui-même le type (et la séparation des champs pour un fichier)
  const isForm = init.body instanceof URLSearchParams || init.body instanceof FormData;
  if (init.body && !isForm) headers["Content-Type"] = "application/json";
  const token = auth.getToken();
  if (withAuth && token) headers["Authorization"] = `Bearer ${token}`;

  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { ...init, headers });
  } catch {
    throw new ApiError(formatError({}, 0), 0, "NETWORK_ERROR");
  }
  if (!res.ok) {
    const body: ErrorBody = await res.json().catch(() => ({}));
    if (res.status === 401 && (body.code === "INVALID_TOKEN" || body.code === "NOT_AUTHENTICATED")) auth.clear();
    throw new ApiError(formatError(body, res.status), res.status, body.code);
  }
  return res;
}

async function request<T>(path: string, init: RequestInit = {}, withAuth = false): Promise<T> {
  const res = await send(path, init, withAuth);
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

/**
 * Appels génériques pour les nouvelles pages (SA-100) : chemin relatif à /api/v1, jeton envoyé si connecté.
 * Exemple : `api.get<Program[]>("/programs")`, `api.post<Application>("/applications", { ... })`.
 */
export const api = {
  get: <T>(path: string) => request<T>(path, {}, true),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) }, true),
  put: <T>(path: string, body: unknown) => request<T>(path, { method: "PUT", body: JSON.stringify(body) }, true),
  patch: <T>(path: string, body: unknown) => request<T>(path, { method: "PATCH", body: JSON.stringify(body) }, true),
  delete: <T = void>(path: string) => request<T>(path, { method: "DELETE" }, true),
  /** Envoi d'un fichier (multipart). */
  upload: <T>(path: string, form: FormData) => request<T>(path, { method: "POST", body: form }, true),
  /** Fichier protégé par le jeton : un simple lien ne l'enverrait pas. */
  file: async (path: string) => (await send(path, {}, true)).blob(),
};

// --- session visiteur ----------------------------------------------------------
function storedSession(): string | null {
  return window.localStorage.getItem(SESSION_KEY);
}

/** Session actuelle, sans en créer une : une réponse d'une autre session ne pourrait pas être jugée. */
function sessionHeader(): Record<string, string> {
  const session = storedSession();
  return session ? { "X-Session-Id": session } : {};
}

export async function getSessionId(forceNew = false): Promise<string> {
  if (!forceNew) {
    const existing = storedSession();
    if (existing) return existing;
  }
  const { session_id } = await request<{ session_id: string }>("/sessions", { method: "POST" });
  window.localStorage.setItem(SESSION_KEY, session_id);
  return session_id;
}

/** Erreurs qui imposent une nouvelle session : expirée, ou rattachée à un compte dont on n'a pas le jeton. */
const SESSION_ERRORS = new Set(["SESSION_EXPIRED", "SESSION_ID_INVALID", "LOGIN_REQUIRED", "FORBIDDEN"]);

async function withSession<T>(call: (sessionId: string) => Promise<T>): Promise<T> {
  try {
    return await call(await getSessionId());
  } catch (e) {
    if (e instanceof ApiError && e.code && SESSION_ERRORS.has(e.code)) return call(await getSessionId(true));
    throw e;
  }
}

// --- chat ----------------------------------------------------------------------
/** Envoie un message : X-Session-Id toujours, JWT en plus si l'utilisateur est connecté. */
export async function sendMessage(
  message: string,
  conversationId?: string,
  inputMode: InputMode = "text",
): Promise<ChatReply> {
  return withSession(async (sessionId) => {
    try {
      return await request<ChatReply>(
        "/chat/messages",
        {
          method: "POST",
          headers: { "X-Session-Id": sessionId },
          body: JSON.stringify({ message, conversation_id: conversationId ?? null, input_mode: inputMode }),
        },
        true,
      );
    } catch (e) {
      // conversation introuvable avec une nouvelle session : on repart sur une nouvelle conversation
      if (e instanceof ApiError && e.code === "CONVERSATION_NOT_FOUND" && conversationId) {
        return sendMessage(message, undefined, inputMode);
      }
      throw e;
    }
  });
}

/** Avis sur une réponse ; null le retire. */
export const sendFeedback = (messageId: string, value: Feedback | null) =>
  request<{ message_id: string; feedback: Feedback | null }>(
    `/chat/messages/${messageId}/feedback`,
    { method: "PUT", headers: sessionHeader(), body: JSON.stringify({ value }) },
    true,
  );

/** Le message vocal est-il activé sur ce serveur ? */
export const voiceStatus = () => request<{ enabled: boolean; max_seconds: number }>("/chat/audio");

/** Transcrit un enregistrement : le texte est relu par le candidat avant l'envoi. */
export const transcribeAudio = (audio: Blob) =>
  withSession((sessionId) => {
    const form = new FormData();
    form.append("file", audio, "message"); // le format est donné par audio.type
    return request<{ text: string; language: string }>(
      "/chat/audio/transcribe",
      { method: "POST", headers: { "X-Session-Id": sessionId }, body: form },
      true,
    );
  });

export const listConversations = () =>
  withSession((sessionId) =>
    request<Conversation[]>("/chat/conversations", { headers: { "X-Session-Id": sessionId } }, true),
  );

export const listMessages = (conversationId: string) =>
  withSession((sessionId) =>
    request<ChatMessage[]>(
      `/chat/conversations/${conversationId}/messages`,
      { headers: { "X-Session-Id": sessionId } },
      true,
    ),
  );

// --- authentification (SA-27) ---------------------------------------------------
export async function register(fullName: string, email: string, password: string): Promise<User> {
  // la session anonyme est transmise : l'historique du chat est rattaché au nouveau compte
  const sessionId = await getSessionId();
  return request<User>("/auth/register", {
    method: "POST",
    headers: { "X-Session-Id": sessionId },
    body: JSON.stringify({ full_name: fullName, email, password }),
  });
}

export async function login(email: string, password: string): Promise<void> {
  const { access_token } = await request<{ access_token: string }>("/auth/login", {
    method: "POST",
    body: new URLSearchParams({ username: email, password }),
  });
  auth.setToken(access_token);
}

export const me = () => request<User>("/auth/me", {}, true);

// --- connexion avec Google / Microsoft / Facebook / LinkedIn (SA-82) -------------
export type OAuthProvider = { name: string; label: string };

/** Fournisseurs configurés côté backend (liste vide si aucun : seuls email + mot de passe restent). */
export const listOAuthProviders = () => request<OAuthProvider[]>("/auth/oauth/providers");

/** Adresse où envoyer le navigateur : le backend redirige vers le fournisseur, puis vers /connexion/oauth. */
export async function oauthStartUrl(provider: string): Promise<string> {
  // la session visiteur est transmise : l'historique du chat est rattaché au compte
  const sessionId = await getSessionId().catch(() => null);
  const query = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : "";
  return `${API_URL}/auth/oauth/${encodeURIComponent(provider)}/start${query}`;
}

const OAUTH_ERRORS: Record<string, string> = {
  OAUTH_DENIED: "Connexion annulée.",
  OAUTH_STATE_INVALID: "La connexion a expiré ou a été commencée dans un autre navigateur : réessayez.",
  OAUTH_FAILED: "Le fournisseur n'a pas répondu correctement : réessayez plus tard.",
  EMAIL_REQUIRED: "Ce compte ne nous donne pas d'adresse email : autorisez l'accès à l'email ou créez un compte.",
  EMAIL_ALREADY_USED:
    "Un compte existe déjà avec cet email : connectez-vous avec votre mot de passe (ce fournisseur ne certifie pas l'email).",
  ACCOUNT_DISABLED: "Ce compte est désactivé.",
};

/** Lit le fragment #token=… ou #error=… renvoyé par le backend ; garde le jeton si présent. */
export function completeOAuth(fragment: string): { ok: true } | { ok: false; message: string } {
  const params = new URLSearchParams(fragment.replace(/^#/, ""));
  const token = params.get("token");
  if (token) {
    auth.setToken(token);
    return { ok: true };
  }
  const code = params.get("error") ?? "OAUTH_FAILED";
  return { ok: false, message: OAUTH_ERRORS[code] ?? OAUTH_ERRORS.OAUTH_FAILED };
}

/** Déconnexion : on oublie le jeton, la session (rattachée au compte) et l'historique local : un poste partagé ne garde rien. */
export function logout() {
  auth.clear();
  window.localStorage.removeItem(SESSION_KEY);
  chatHistory.clear();
}

// --- catalogue, tarifs, synchronisation et matières (SA-96) ---------------------
export type Institution = { code: string; name: string; city: string | null };
export type ProgramLevel = "licence" | "prepa" | "ingenieur" | "master" | "autre";

export type ProgramSummary = {
  code: string;
  name: string;
  level: ProgramLevel;
  duration_years: number | null;
  institution: Institution;
};

export type ProgramFee = {
  academic_year: string;
  fee_type: string;
  amount: string;
  currency: string;
  is_official: boolean;
};

export type AdmissionRequirement = {
  bac_sections: string[];
  min_average: string | null;
  required_diploma: string | null;
  notes: string | null;
};

export type ProgramDetail = {
  code: string;
  name: string;
  level: ProgramLevel;
  specialization: string | null;
  duration_years: number | null;
  language: string | null;
  description: string | null;
  career_outcomes: string[];
  bridges: string[];
  source_url: string | null;
  requirements: AdmissionRequirement[];
  fees: ProgramFee[];
  institution: Institution;
  data_source: string;
  last_synced_at: string | null;
  updated_at: string;
};

export type ProgramCourse = {
  id?: number;
  code: string | null;
  name: string;
  semester: string | null;
  description: string | null;
  competencies: string[];
  credits: string | null;
  hours: string | null;
  is_required: boolean;
  position: number;
};

export type CatalogSource = { code: string; name: string; url: string };

export type SyncRun = {
  id: number;
  trigger: string;
  dry_run: boolean;
  status: string;
  started_at: string;
  finished_at: string | null;
  stats: Record<string, Record<string, number>>;
  changes: Record<string, unknown>[];
  errors: string[];
};

export type SyncTriggerResponse = {
  detail: string;
  sites: string[] | string;
  dry_run: boolean;
};

export const listInstitutions = () => request<Institution[]>("/institutions");

export const listPrograms = (filters?: { institution?: string; level?: string }) => {
  const params = new URLSearchParams();
  if (filters?.institution) params.set("institution", filters.institution);
  if (filters?.level) params.set("level", filters.level);
  const qs = params.toString();
  return request<ProgramSummary[]>(`/programs${qs ? `?${qs}` : ""}`);
};

export const getProgram = (code: string) => request<ProgramDetail>(`/programs/${encodeURIComponent(code)}`);

export const listProgramCourses = (code: string) =>
  request<ProgramCourse[]>(`/programs/${encodeURIComponent(code)}/courses`);

export const replaceProgramCourses = (code: string, courses: Omit<ProgramCourse, "id">[]) =>
  request<ProgramCourse[]>(
    `/programs/${encodeURIComponent(code)}/courses`,
    { method: "PUT", body: JSON.stringify(courses) },
    true,
  );

export const listCatalogSources = () => request<CatalogSource[]>("/admin/catalog/sources", {}, true);

export const triggerCatalogSync = (options: { dry_run: boolean; sites?: string[] }) => {
  const params = new URLSearchParams();
  params.set("dry_run", String(options.dry_run));
  for (const site of options.sites ?? []) params.append("site", site);
  return request<SyncTriggerResponse>(`/admin/catalog/sync?${params.toString()}`, { method: "POST" }, true);
};

export const listCatalogSyncRuns = (limit = 20) =>
  request<SyncRun[]>(`/admin/catalog/sync-runs?limit=${limit}`, {}, true);
