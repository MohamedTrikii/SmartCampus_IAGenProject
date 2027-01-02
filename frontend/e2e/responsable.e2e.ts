import { expect, test } from "@playwright/test";
import { ADMIN, ask, capture, makePdf, openAs } from "./outils";

const TITLE = "Guide fictif de la bibliotheque";
const QUESTION = "Quels sont les horaires de la bibliotheque fictive pour les etudiants ?";
const TEXT =
  "Document fictif de test. Les horaires de la bibliotheque fictive pour les etudiants sont de huit heures a midi, " +
  "du lundi au vendredi, sur presentation de la carte fictive.";

test("responsable → document → indexation → réponse du chat avec sa source", async ({ page, browser }) => {
  const admin = await openAs(browser, ADMIN);
  const sheet = admin.getByRole("listitem").filter({ hasText: TITLE });

  await test.step("il dépose un PDF, indexé sans recharger la page", async () => {
    await admin.goto("/gestion/documents");
    await admin.getByLabel("Fichier PDF").setInputFiles({
      name: "guide-fictif.pdf", mimeType: "application/pdf", buffer: makePdf(TEXT),
    });
    await admin.getByLabel("Titre").fill(TITLE);
    await admin.getByLabel("Type").selectOption("procedure");
    await admin.getByRole("button", { name: "Déposer le document" }).click();
    await expect(sheet.getByText("Non publié", { exact: true })).toBeVisible();
    await expect(sheet.getByText("Indexé", { exact: true })).toBeVisible({ timeout: 20_000 });
  });

  await test.step("tant qu'il n'est pas publié, le chat ne le cite pas", async () => {
    await page.goto("/");
    const answer = await ask(page, QUESTION);
    await expect(answer).not.toContainText("huit heures");
    await expect(answer.getByLabel("Sources officielles")).toHaveCount(0);
  });

  await test.step("une fois publié par le responsable, le chat répond avec sa source", async () => {
    await sheet.getByText(TITLE).first().click();
    await sheet.getByRole("button", { name: "Publier", exact: true }).click();
    await expect(sheet.getByText("Le chat peut citer ce document.")).toBeVisible();
    await capture(admin, "6-documents");
    const answer = await ask(page, QUESTION);
    await expect(answer).toContainText("huit heures a midi");
    await expect(answer.getByLabel("Sources officielles")).toContainText(TITLE);
    await capture(page, "7-chat-avec-source");
  });

  await test.step("retiré de la publication, il n'est plus cité", async () => {
    await sheet.getByRole("button", { name: "Retirer de la publication" }).click();
    await expect(sheet.getByText("Non publié", { exact: true })).toBeVisible();
    const answer = await ask(page, QUESTION);
    await expect(answer.getByLabel("Sources officielles")).toHaveCount(0);
  });
});

test("avis : le candidat signale une mauvaise réponse, l'administrateur la relit", async ({ page, browser }) => {
  await page.goto("/");
  const answer = await ask(page, "Question fictive pour donner un avis");
  const bad = answer.getByRole("button", { name: "Réponse fausse ou inutile" });
  await bad.click();
  await expect(bad).toHaveAttribute("aria-pressed", "true");
  await expect(answer.getByRole("status")).toContainText("Merci");
  await page.reload(); // l'avis est gardé par le serveur
  await expect(page.getByRole("button", { name: "Réponse fausse ou inutile" })).toHaveAttribute("aria-pressed", "true");

  const admin = await openAs(browser, ADMIN);
  await admin.goto("/gestion/avis");
  await expect(admin.getByRole("listitem").filter({ hasText: "Question fictive pour donner un avis" })).toBeVisible();

  await page.getByRole("button", { name: "Réponse fausse ou inutile" }).click();
  await expect(page.getByText("Avis retiré.")).toBeVisible();
});
