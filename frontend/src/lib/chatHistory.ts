// Historique du chat enregistré dans le navigateur (SA-81).
// Un visiteur sans compte retrouve ses discussions quand il revient sur le site, même si sa session
// serveur a expiré. Le backend reste la source de vérité : ce cache sert à l'affichage immédiat et en secours.
import type { ChatMessage } from "./api";

export const HISTORY_KEY = "smartcampus_chat_history";
export const LAST_CONVERSATION_KEY = "smartcampus_last_conversation";
export const MAX_CONVERSATIONS = 20;
export const MAX_MESSAGES = 100;

export type StoredConversation = {
  id: string;
  title: string;
  updatedAt: string; // ISO 8601
  messages: ChatMessage[];
};

type KeyValueStorage = Pick<Storage, "getItem" | "setItem" | "removeItem">;

const byMostRecent = (a: StoredConversation, b: StoredConversation) => b.updatedAt.localeCompare(a.updatedAt);

export function createChatHistory(storage: () => KeyValueStorage | null) {
  function readAll(): StoredConversation[] {
    const raw = storage()?.getItem(HISTORY_KEY);
    if (!raw) return [];
    try {
      const data = JSON.parse(raw);
      return Array.isArray(data) ? data.filter(isStoredConversation) : [];
    } catch {
      return []; // contenu corrompu : on repart d'un historique vide
    }
  }

  function writeAll(conversations: StoredConversation[]) {
    const s = storage();
    if (!s) return;
    let kept = conversations;
    // si le navigateur manque de place, on abandonne les conversations les plus anciennes
    while (kept.length) {
      try {
        s.setItem(HISTORY_KEY, JSON.stringify(kept));
        return;
      } catch {
        kept = kept.slice(0, -1);
      }
    }
    s.removeItem(HISTORY_KEY);
  }

  return {
    /** Conversations de cet appareil, la plus récente d'abord. */
    list(): StoredConversation[] {
      return readAll().sort(byMostRecent);
    },

    get(id: string): StoredConversation | undefined {
      return readAll().find((c) => c.id === id);
    },

    /** Enregistre (ou remplace) une conversation et la marque comme la dernière ouverte. */
    save(id: string, messages: ChatMessage[], title?: string) {
      const all = readAll();
      const previous = all.find((c) => c.id === id);
      const firstQuestion = messages.find((m) => m.role === "user")?.content ?? "";
      const entry: StoredConversation = {
        id,
        title: (title ?? previous?.title ?? firstQuestion).slice(0, 80) || "Conversation",
        updatedAt: new Date().toISOString(),
        messages: messages.slice(-MAX_MESSAGES).map(({ role, content, language }) => ({ role, content, language })),
      };
      const others = all.filter((c) => c.id !== id).sort(byMostRecent);
      writeAll([entry, ...others].slice(0, MAX_CONVERSATIONS));
      storage()?.setItem(LAST_CONVERSATION_KEY, id);
    },

    remove(id: string) {
      writeAll(readAll().filter((c) => c.id !== id));
      if (storage()?.getItem(LAST_CONVERSATION_KEY) === id) storage()?.removeItem(LAST_CONVERSATION_KEY);
    },

    lastId(): string | null {
      return storage()?.getItem(LAST_CONVERSATION_KEY) ?? null;
    },

    /** « Nouvelle conversation » : on garde l'historique mais on ne rouvre plus la dernière. */
    forgetLast() {
      storage()?.removeItem(LAST_CONVERSATION_KEY);
    },

    /** Déconnexion sur un poste partagé : rien ne reste dans le navigateur. */
    clear() {
      storage()?.removeItem(HISTORY_KEY);
      storage()?.removeItem(LAST_CONVERSATION_KEY);
    },
  };
}

function isStoredConversation(value: unknown): value is StoredConversation {
  const c = value as StoredConversation;
  return (
    typeof c === "object" && c !== null && typeof c.id === "string" && typeof c.title === "string" &&
    typeof c.updatedAt === "string" && Array.isArray(c.messages)
  );
}

export const chatHistory = createChatHistory(() => (typeof window === "undefined" ? null : window.localStorage));
