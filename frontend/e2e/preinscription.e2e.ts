import { expect, test } from "@playwright/test";
import { ADMIN, createAccount, makePdf, openAs, PASSWORD } from "./outils";

const PROGRAM = "IIT-LIC-INFO";

test("SA-89 : sauvegarde, reprise, justificatif et consultation par le responsable", async ({
  browser,
  request,
}) => {
  const candidate = await createAccount(request, "preinscription.persist@exemple.tn", "Candidat Persistance");
  const page = await openAs(browser, candidate);

  await page.goto("/preinscription");
  await page.getByRole("button", { name: "Commencer ma préinscription" }).click();
  await page.getByLabel("Formation choisie").selectOption(PROGRAM);
  await page.getByRole("button", { name: "Enregistrer le brouillon et continuer" }).click();
  await page.getByLabel("(obligatoire)").fill("Bac obtenu");
  await page.locator("#draft-consent").check();
  await page.getByRole("button", { name: "Sauvegarder et voir le récapitulatif" }).click();

  await page.getByRole("button", { name: "Modifier" }).click();
  const autosave = page.waitForResponse((response) =>
    response.url().includes("/applications/") &&
    response.url().endsWith("/draft") &&
    response.request().method() === "PATCH",
  );
  await page.getByPlaceholder("ex. 14,5").fill("14,5");
  await autosave;

  const resumedPage = await openAs(browser, candidate);
  await resumedPage.goto("/preinscription");
  await resumedPage.getByRole("button", { name: "Continuer" }).click();
  await resumedPage.getByRole("button", { name: "Continuer" }).click();
  await expect(resumedPage.getByLabel("(obligatoire)")).toHaveValue("Bac obtenu");
  await expect(resumedPage.getByPlaceholder("ex. 14,5")).toHaveValue("14.5");
  await resumedPage.getByRole("button", { name: "Sauvegarder et voir le récapitulatif" }).click();
  await resumedPage.getByLabel("Diplôme").setInputFiles({
    name: "diplome.pdf",
    mimeType: "application/pdf",
    buffer: makePdf("Diplome fictif"),
  });
  await expect(resumedPage.getByText("diplome.pdf")).toBeVisible();
  await resumedPage.locator("#consent").check();
  await resumedPage.getByRole("button", { name: "Soumettre ma préinscription" }).click();

  const submission = resumedPage.getByRole("status").filter({ hasText: "soumise" });
  await expect(submission).toBeVisible();
  const reference = (await submission.innerText()).match(/PRE-\d{4}-\d+/)?.[0];
  expect(reference).toBeTruthy();

  const staffPage = await openAs(browser, ADMIN);
  await staffPage.goto("/gestion/dossiers");
  await staffPage.getByRole("button", { name: reference! }).click();
  await expect(staffPage.getByText("diplome.pdf")).toBeVisible();
  const [download] = await Promise.all([
    staffPage.waitForEvent("download"),
    staffPage.getByRole("button", { name: "Télécharger" }).click(),
  ]);
  expect(download.suggestedFilename()).toBe("diplome.pdf");
});
