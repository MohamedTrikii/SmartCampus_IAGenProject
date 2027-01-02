import { APIRequestContext, expect, test } from "@playwright/test";
import { API, createAccount, openAs } from "./outils";

/** Lien du dernier email reçu (serveur d'email simulé, backend/tests/e2e/serveur.py). */
async function lastLink(request: APIRequestContext, to: string, subject: string): Promise<string> {
  let link = "";
  await expect(async () => {
    const emails: { to: string; subject: string; body: string }[] =
      await (await request.get(API.replace("/api/v1", "/test/emails"))).json();
    const email = emails.filter((e) => e.to === to && e.subject.includes(subject)).pop();
    link = email?.body.match(/https?:\/\/\S+/)?.[0] ?? "";
    expect(link).not.toBe("");
  }).toPass({ timeout: 10_000 });
  return new URL(link).pathname + new URL(link).hash;
}

test("le candidat confirme son adresse, puis retrouve l'accès après un mot de passe oublié", async ({ browser, request }) => {
  const account = await createAccount(request, "oubli@exemple.tn", "Candidat Fictif");
  const page = await openAs(browser, account);
  await page.goto("/mon-espace");
  const notice = page.getByRole("region", { name: "Adresse email à confirmer" });
  await expect(notice).toContainText("oubli@exemple.tn");
  await notice.getByRole("button", { name: "Renvoyer le lien" }).click();
  await expect(notice.getByRole("status")).toBeVisible();

  await page.goto(await lastLink(request, account.email, "confirmez"));
  await page.getByRole("button", { name: "Confirmer mon adresse" }).click();
  await expect(page.getByRole("status")).toContainText("confirmée");
  expect(page.url()).not.toContain("token");
  await page.getByRole("link", { name: "Aller à Mon espace" }).click();
  await expect(page.getByRole("heading", { name: "Bonjour Candidat Fictif" })).toBeVisible();
  await expect(notice).toHaveCount(0);

  const other = await (await browser.newContext()).newPage(); // un autre appareil, non connecté
  await other.goto("/connexion");
  await other.getByRole("link", { name: "Mot de passe oublié ?" }).click();
  await other.getByLabel("Email").fill(account.email);
  await other.getByRole("button", { name: "Recevoir le lien" }).click();
  await expect(other.getByRole("status")).toContainText("30 minutes");
  const link = await lastLink(request, account.email, "nouveau mot de passe");
  await other.goto(link);
  await other.getByLabel("Nouveau mot de passe").fill("nouveau-mot-2");
  await other.getByLabel("Confirmer le mot de passe").fill("nouveau-mot-2");
  await other.getByRole("button", { name: "Changer le mot de passe" }).click();
  await expect(other.getByRole("status")).toContainText("changé");

  await page.goto("/mon-espace"); // l'ancienne connexion est coupée
  await expect(page.getByRole("heading", { name: "Connexion" })).toBeVisible();
  await openAs(browser, { email: account.email, password: "nouveau-mot-2" });
  await other.goto("/connexion");
  await other.goto(link); // le lien ne sert qu'une fois
  await other.getByLabel("Nouveau mot de passe").fill("encore-un-autre-3");
  await other.getByLabel("Confirmer le mot de passe").fill("encore-un-autre-3");
  await other.getByRole("button", { name: "Changer le mot de passe" }).click();
  await expect(other.getByRole("alert").filter({ hasText: "déjà servi" })).toBeVisible();
});
