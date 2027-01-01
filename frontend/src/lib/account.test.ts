import { describe, expect, it } from "vitest";
import { linkToken, passwordProblem } from "./account";

describe("liens de compte", () => {
  it("lit le jeton du lien", () => {
    expect(linkToken("#token=abc.def-1_2")).toBe("abc.def-1_2");
    for (const hash of ["", "#", "#token=", "#autre=1"]) expect(linkToken(hash)).toBeNull();
  });

  it("vérifie le nouveau mot de passe avant l'envoi", () => {
    expect(passwordProblem("court", "court")).toContain("8 caractères");
    expect(passwordProblem("motdepasse1", "motdepasse2")).toContain("ne correspondent pas");
    expect(passwordProblem("motdepasse1", "motdepasse1")).toBeNull();
  });
});
