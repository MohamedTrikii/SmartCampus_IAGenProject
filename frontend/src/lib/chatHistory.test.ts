import { beforeEach, describe, expect, it } from "vitest";
import { createChatHistory, HISTORY_KEY, LAST_CONVERSATION_KEY, MAX_CONVERSATIONS, MAX_MESSAGES } from "./chatHistory";

class MemoryStorage {
  data = new Map<string, string>();
  quota = Infinity; // taille maximale d'une valeur, pour simuler un navigateur plein
  getItem(key: string) {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string) {
    if (value.length > this.quota) throw new Error("QuotaExceededError");
    this.data.set(key, value);
  }
  removeItem(key: string) {
    this.data.delete(key);
  }
}

let storage: MemoryStorage;
let history: ReturnType<typeof createChatHistory>;

beforeEach(() => {
  storage = new MemoryStorage();
  history = createChatHistory(() => storage);
});

const q = (content: string) => ({ role: "user" as const, content });
const a = (content: string) => ({ role: "assistant" as const, content, language: "fr" });

describe("historique du chat dans le navigateur (SA-81)", () => {
  it("retrouve la dernière conversation après réouverture", () => {
    history.save("c1", [q("chnowa el far9 bin prepa w licence ?"), a("La prépa...")]);
    const reopened = createChatHistory(() => storage); // nouvel onglet, même navigateur
    expect(reopened.lastId()).toBe("c1");
    expect(reopened.get("c1")?.messages).toHaveLength(2);
    expect(reopened.get("c1")?.title).toBe("chnowa el far9 bin prepa w licence ?");
  });

  it("liste les conversations de la plus récente à la plus ancienne", async () => {
    history.save("c1", [q("première")]);
    await new Promise((r) => setTimeout(r, 2));
    history.save("c2", [q("deuxième")]);
    expect(history.list().map((c) => c.id)).toEqual(["c2", "c1"]);
  });

  it("met à jour une conversation sans changer son titre", () => {
    history.save("c1", [q("question 1")]);
    history.save("c1", [q("question 1"), a("réponse"), q("question 2")]);
    expect(history.list()).toHaveLength(1);
    expect(history.get("c1")?.title).toBe("question 1");
    expect(history.get("c1")?.messages).toHaveLength(3);
  });

  it("limite le nombre de conversations et de messages", () => {
    for (let i = 0; i < MAX_CONVERSATIONS + 5; i++) history.save(`c${i}`, [q(`q${i}`)]);
    expect(history.list()).toHaveLength(MAX_CONVERSATIONS);
    const many = Array.from({ length: MAX_MESSAGES + 10 }, (_, i) => q(`m${i}`));
    history.save("long", many);
    expect(history.get("long")?.messages).toHaveLength(MAX_MESSAGES);
    expect(history.get("long")?.messages.at(-1)?.content).toBe(`m${MAX_MESSAGES + 9}`);
  });

  it("ignore un contenu corrompu", () => {
    storage.setItem(HISTORY_KEY, "{pas du json");
    expect(history.list()).toEqual([]);
    storage.setItem(HISTORY_KEY, JSON.stringify([{ id: 1 }, { id: "ok", title: "t", updatedAt: "x", messages: [] }]));
    expect(history.list().map((c) => c.id)).toEqual(["ok"]);
  });

  it("abandonne les plus anciennes conversations quand le navigateur est plein", () => {
    history.save("ancienne", [q("x".repeat(200))]);
    storage.quota = 400;
    history.save("nouvelle", [q("y".repeat(200))]);
    expect(history.list().map((c) => c.id)).toEqual(["nouvelle"]);
  });

  it("« nouvelle conversation » garde l'historique ; la déconnexion efface tout", () => {
    history.save("c1", [q("q")]);
    history.forgetLast();
    expect(history.lastId()).toBeNull();
    expect(history.list()).toHaveLength(1);
    history.save("c1", [q("q")]);
    history.clear();
    expect(storage.getItem(HISTORY_KEY)).toBeNull();
    expect(storage.getItem(LAST_CONVERSATION_KEY)).toBeNull();
  });

  it("fonctionne sans navigateur (rendu serveur)", () => {
    const ssr = createChatHistory(() => null);
    ssr.save("c1", [q("q")]);
    expect(ssr.list()).toEqual([]);
    expect(ssr.lastId()).toBeNull();
  });
});
