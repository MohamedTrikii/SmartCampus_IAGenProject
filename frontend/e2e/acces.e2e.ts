import { expect, test } from "@playwright/test";
import { createAccount, openAs } from "./outils";

const STAFF_PAGES = ["/gestion/documents", "/gestion/catalogue", "/gestion/regles", "/gestion/dossiers"];

test("un visiteur est invité à se connecter avant une démarche ou une page de gestion", async ({ page }) => {
  for (const path of ["/preinscription", "/rendez-vous", ...STAFF_PAGES]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { name: "Connexion" }), path).toBeVisible();
  }
});

test("un candidat n'accède pas aux pages de gestion", async ({ browser, request }) => {
  const page = await openAs(browser, await createAccount(request, "candidat.acces@exemple.tn", "Candidat Fictif"));
  for (const path of STAFF_PAGES) {
    await page.goto(path);
    await expect(page.getByText("Accès réservé"), path).toBeVisible();
  }
});
