import { describe, expect, it } from "vitest";
import {
  OAUTH_NEXT_KEY,
  accountLinks,
  conversationPath,
  createOAuthReturn,
  createResumeStore,
  demarcheLabel,
} from "./resume";
import { safeNext } from "./navigation";

function memoryStorage() {
  const data = new Map<string, string>();
  return {
    getItem: (k: string) => data.get(k) ?? null,
    setItem: (k: string, v: string) => void data.set(k, v),
    removeItem: (k: string) => void data.delete(k),
    data,
  };
}

describe("liens de connexion", () => {
  it("ramènent à la même conversation après la connexion ou l'inscription", () => {
    const links = accountLinks("c-42");
    expect(conversationPath("c-42")).toBe("/?c=c-42");
    expect(links.login).toBe("/connexion?next=%2F%3Fc%3Dc-42");
    expect(links.register).toBe("/inscription?next=%2F%3Fc%3Dc-42");
    // la page de connexion accepte bien ce retour (adresse interne)
    expect(safeNext(new URLSearchParams(links.login.split("?")[1]).get("next"))).toBe("/?c=c-42");
  });

  it("nomme la démarche, avec une formulation générale si elle est inconnue", () => {
    expect(demarcheLabel("preinscription")).toBe("faire votre préinscription");
    expect(demarcheLabel("rendez_vous")).toBe("prendre un rendez-vous");
    expect(demarcheLabel("nouvelle_demarche")).toBe("continuer cette démarche");
  });
});

describe("démarche à reprendre", () => {
  it("n'est proposée que pour sa conversation, puis oubliée", () => {
    const storage = memoryStorage();
    const store = createResumeStore(() => storage);
    store.save({ conversationId: "c-1", message: "Je veux m'inscrire en prépa", demarche: "preinscription" });
    expect(store.peek("c-2")).toBeNull();
    expect(store.peek("c-1")?.message).toBe("Je veux m'inscrire en prépa");
    store.clear();
    expect(store.peek("c-1")).toBeNull();
  });

  it("ignore un contenu corrompu", () => {
    const storage = memoryStorage();
    storage.setItem("smartcampus_resume", "{pas du json");
    expect(createResumeStore(() => storage).peek("c-1")).toBeNull();
    storage.setItem("smartcampus_resume", JSON.stringify({ conversationId: "c-1" }));
    expect(createResumeStore(() => storage).peek("c-1")).toBeNull();
  });
});

describe("retour après Google / Microsoft / Facebook / LinkedIn", () => {
  it("revient à la page demandée une seule fois", () => {
    const storage = memoryStorage();
    const oauth = createOAuthReturn(() => storage);
    oauth.save("/?c=c-7");
    expect(oauth.take()).toBe("/?c=c-7");
    expect(storage.data.has(OAUTH_NEXT_KEY)).toBe(false);
    expect(oauth.take()).toBe("/mon-espace"); // rien de gardé : Mon espace
  });

  it("refuse une adresse externe", () => {
    const storage = memoryStorage();
    const oauth = createOAuthReturn(() => storage);
    oauth.save("https://exemple.com/piege");
    expect(oauth.take()).toBe("/mon-espace");
    storage.setItem(OAUTH_NEXT_KEY, "//exemple.com"); // valeur modifiée à la main
    expect(oauth.take()).toBe("/mon-espace");
  });
});
