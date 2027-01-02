import { describe, expect, it } from "vitest";
import { canSee, gestionPagesFor, isActive, loginHref, menuFor, PAGES, safeNext } from "./navigation";
import { ROLES, roleLabel } from "./roles";

const hrefs = (pages: { href: string }[]) => pages.map((p) => p.href);

describe("menu selon le rôle", () => {
  it("un visiteur voit seulement les pages publiques", () => {
    expect(hrefs(menuFor(null))).toEqual(["/", "/formations", "/orientation"]);
  });

  it("un candidat voit ses démarches mais pas la gestion", () => {
    // dans l'ordre du parcours : préinscription, QCM, puis rendez-vous
    expect(hrefs(menuFor("candidate"))).toEqual([
      "/", "/formations", "/orientation", "/preinscription", "/qcm", "/rendez-vous",
    ]);
  });

  it("le personnel voit la gestion mais pas les démarches du candidat", () => {
    for (const role of ROLES.filter((r) => r !== "candidate")) {
      const menu = hrefs(menuFor(role));
      expect(menu).toContain("/gestion");
      expect(menu).not.toContain("/preinscription");
    }
  });

  it("les documents officiels sont réservés à l'administrateur", () => {
    expect(hrefs(gestionPagesFor("admin"))).toEqual(["/gestion/documents", "/gestion/catalogue", "/gestion/regles", "/gestion/dossiers", "/gestion/avis"]);
    expect(hrefs(gestionPagesFor("academic_iit"))).toEqual(["/gestion/catalogue", "/gestion/regles", "/gestion/dossiers"]);
    expect(hrefs(gestionPagesFor("interviewer"))).toEqual(["/gestion/dossiers"]);
    expect(gestionPagesFor("candidate")).toEqual([]);
  });

  it("une page « connecté » demande seulement un compte", () => {
    expect(canSee("signed-in", null)).toBe(false);
    expect(canSee("signed-in", "candidate")).toBe(true);
  });

  it("chaque écran en construction indique son ticket et son responsable", () => {
    for (const p of PAGES.filter((p) => !p.ready)) {
      expect(p.ticket, p.href).toMatch(/^SA-\d+/);
      expect(p.owner, p.href).toBeTruthy();
    }
  });

  it("un rôle inconnu garde son code comme libellé", () => {
    expect(roleLabel("admin")).toBe("Administrateur");
    expect(roleLabel("autre")).toBe("autre");
  });
});

describe("retour après connexion", () => {
  it("accepte seulement un chemin interne", () => {
    expect(safeNext("/preinscription")).toBe("/preinscription");
    expect(safeNext("/gestion/dossiers?statut=soumis")).toBe("/gestion/dossiers?statut=soumis");
    expect(safeNext(null)).toBe("/mon-espace");
    expect(safeNext("https://exemple.com")).toBe("/mon-espace");
    expect(safeNext("//exemple.com")).toBe("/mon-espace");
    expect(safeNext("/\\exemple.com")).toBe("/mon-espace");
  });

  it("le lien de connexion encode la page de retour", () => {
    expect(loginHref("/rendez-vous")).toBe("/connexion?next=%2Frendez-vous");
  });

  it("surligne la page et ses sous-pages, l'accueil seulement sur /", () => {
    expect(isActive("/gestion", "/gestion/documents")).toBe(true);
    expect(isActive("/gestion", "/gestionnaire")).toBe(false);
    expect(isActive("/", "/formations")).toBe(false);
    expect(isActive("/", "/")).toBe(true);
  });
});
