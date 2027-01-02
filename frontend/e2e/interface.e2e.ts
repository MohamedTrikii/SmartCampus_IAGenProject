import { expect, test } from "@playwright/test";
import { createAccount, openAs } from "./outils";

test("mobile : tout le menu tient derrière un bouton et se referme après un choix", async ({ browser, request }) => {
  const page = await openAs(browser, await createAccount(request, "menu.mobile@exemple.tn", "Compte Fictif"));
  await page.setViewportSize({ width: 375, height: 740 });
  const appointments = page.getByRole("link", { name: "Rendez-vous", exact: true });
  await expect(appointments).toBeHidden();

  const toggle = page.getByRole("button", { name: "Menu" });
  expect((await page.locator(".topbar").boundingBox())!.height).toBeLessThan(70); // une seule ligne
  await toggle.click();
  await expect(appointments).toBeInViewport();
  await expect(page.getByRole("button", { name: "Déconnexion" })).toBeInViewport();

  await appointments.click();
  await expect(page).toHaveURL(/rendez-vous/);
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
});

test("orientation : sans condition saisie, aucune formation n'est dite accessible", async ({ page }) => {
  await page.goto("/orientation");
  await page.getByRole("button", { name: "Voir mes formations" }).click();
  await expect(page.getByRole("heading", { name: /Conditions d'accès non renseignées/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: /Accessibles avec votre profil/ })).toHaveCount(0);
});

test("une adresse inconnue affiche une page en français", async ({ page }) => {
  await page.goto("/page-inexistante");
  await expect(page.getByRole("heading", { name: "Page introuvable" })).toBeVisible();
});

test("chat : un message écrit avant la fin du chargement peut être envoyé", async ({ page }) => {
  let release = () => {};
  const loaded = new Promise<void>((resolve) => { release = resolve; });
  await page.route("**/_next/static/**/*.js", async (route) => { await loaded; await route.continue(); });
  await page.goto("/", { waitUntil: "commit" });
  const field = page.getByLabel("Message", { exact: true });
  await field.fill("Bonjour, quelles licences proposez-vous ?");
  release();
  await expect(page.getByRole("button", { name: "Envoyer" })).toBeEnabled();
  await expect(field).toHaveValue("Bonjour, quelles licences proposez-vous ?");
});
