// Connexion progressive et reprise du dialogue (SA-84).
// Le visiteur discute sans compte. Quand il veut commencer une démarche (préinscription, rendez-vous, QCM ou
// entretien, suivi du dossier), le backend renvoie `login_required` : le chat propose de se connecter ou de créer
// un compte, puis ramène à la même conversation (/?c=<id>), que le backend a rattachée au compte.
import { loginHref, safeNext } from "./navigation";

/** Démarches signalées par le backend (app/agent/account.py, ChatOut.login_required). */
export type Demarche = "preinscription" | "rendez_vous" | "entretien" | "suivi";

export const DEMARCHE_LABELS: Record<Demarche, string> = {
  preinscription: "faire votre préinscription",
  rendez_vous: "prendre un rendez-vous",
  entretien: "passer le QCM ou l'entretien",
  suivi: "suivre votre dossier",
};

/** Libellé d'une démarche ; valeur inconnue (backend plus récent) : formulation générale. */
export function demarcheLabel(demarche: string): string {
  return DEMARCHE_LABELS[demarche as Demarche] ?? "continuer cette démarche";
}

export const conversationPath = (conversationId: string) => `/?c=${encodeURIComponent(conversationId)}`;

/** Liens « Se connecter » et « Créer un compte » qui ramènent à la conversation. */
export function accountLinks(conversationId: string): { login: string; register: string } {
  const back = conversationPath(conversationId);
  return { login: loginHref(back), register: `/inscription?next=${encodeURIComponent(back)}` };
}

type KeyValueStorage = Pick<Storage, "getItem" | "setItem" | "removeItem">;
const sessionStore = (): KeyValueStorage | null => (typeof window === "undefined" ? null : window.sessionStorage);

export const RESUME_KEY = "smartcampus_resume";
export const OAUTH_NEXT_KEY = "smartcampus_oauth_next";

/** Démarche à reprendre après la connexion : gardée le temps de l'onglet seulement. */
export type PendingResume = { conversationId: string; message: string; demarche: string };

export function createResumeStore(storage: () => KeyValueStorage | null = sessionStore) {
  return {
    save(resume: PendingResume) {
      storage()?.setItem(RESUME_KEY, JSON.stringify(resume));
    },
    /** La démarche en attente pour cette conversation, sinon null. */
    peek(conversationId: string): PendingResume | null {
      const raw = storage()?.getItem(RESUME_KEY);
      if (!raw) return null;
      try {
        const value = JSON.parse(raw) as PendingResume;
        const valid = typeof value?.message === "string" && typeof value?.demarche === "string";
        return valid && value.conversationId === conversationId ? value : null;
      } catch {
        return null;
      }
    },
    clear() {
      storage()?.removeItem(RESUME_KEY);
    },
  };
}

export const pendingResume = createResumeStore();

/**
 * Page où revenir après Google / Microsoft / Facebook / LinkedIn : le fournisseur renvoie toujours vers
 * /connexion/oauth, on garde donc `next` avant de partir (contrôlé par safeNext au retour).
 */
export function createOAuthReturn(storage: () => KeyValueStorage | null = sessionStore) {
  return {
    save(next: string) {
      storage()?.setItem(OAUTH_NEXT_KEY, safeNext(next));
    },
    take(): string {
      const next = storage()?.getItem(OAUTH_NEXT_KEY) ?? null;
      storage()?.removeItem(OAUTH_NEXT_KEY);
      return safeNext(next);
    },
  };
}

export const oauthReturn = createOAuthReturn();
