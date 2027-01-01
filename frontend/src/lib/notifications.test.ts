import { describe, expect, it } from "vitest";
import { forScreen } from "./notifications";

describe("notifications", () => {
  it("garde le texte utile et ouvre l'écran de l'application", () => {
    const body =
      "Bonjour Amira,\n\nUn complément est demandé.\n\nMessage du responsable : relevé illisible\n\n" +
      "http://localhost:3000/preinscription\n\nL'équipe SmartCampus\nMessage automatique.";
    expect(forScreen(body)).toEqual({
      text: "Un complément est demandé.\n\nMessage du responsable : relevé illisible",
      path: "/preinscription",
    });
  });

  it("affiche tel quel un texte sans lien", () => {
    expect(forScreen("Bonjour")).toEqual({ text: "Bonjour", path: null });
  });
});
