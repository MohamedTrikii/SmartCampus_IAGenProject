import { expect, test } from "@playwright/test";
import { CONSENT_VERSION } from "../src/lib/preinscription";
import { ADMIN, API, createAccount, makePdf, openAs, PASSWORD } from "./outils";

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
  await resumedPage.getByLabel("Diplôme", { exact: true }).setInputFiles({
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

test("SA-89 : la réponse tardive d'un dossier ne remplit pas un autre dossier", async ({ browser, request }) => {
  const candidate = await createAccount(request, "preinscription.croisee@exemple.tn", "Candidat Deux Dossiers");
  const login = await request.post(`${API}/auth/login`, {
    form: { username: candidate.email, password: candidate.password },
  });
  const headers = { Authorization: `Bearer ${(await login.json()).access_token}` };
  const references: string[] = [];
  for (const level of ["Niveau dossier A", "Niveau dossier B"]) {
    const created = await request.post(`${API}/applications`, { data: { program_code: PROGRAM }, headers });
    const { reference } = await created.json();
    const saved = await request.patch(`${API}/applications/${reference}/draft`, {
      data: { consent_for_draft: true, consent_text_version: CONSENT_VERSION, academic: { current_level: level } },
      headers,
    });
    expect(saved.ok(), await saved.text()).toBeTruthy();
    references.push(reference);
  }
  const [slow, fast] = references;

  const page = await openAs(browser, candidate);
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  await page.route(`**/applications/${slow}/draft`, async (route) => {
    await held;
    await route.continue();
  });
  await page.goto("/preinscription");
  const open = (reference: string) =>
    page.getByRole("listitem").filter({ hasText: reference }).getByRole("button", { name: "Continuer" }).click();
  await open(slow);
  await page.getByRole("button", { name: "Retour" }).click();
  await open(fast);
  await page.getByRole("button", { name: "Continuer" }).click();
  await expect(page.getByLabel("(obligatoire)")).toHaveValue("Niveau dossier B");

  const late = page.waitForResponse((r) => r.url().endsWith(`/applications/${slow}/draft`) && r.request().method() === "GET");
  release();
  await late;
  await page.waitForTimeout(1_000); // plus long que le délai de sauvegarde automatique (700 ms)
  await expect(page.getByLabel("(obligatoire)")).toHaveValue("Niveau dossier B");
  const kept = await request.get(`${API}/applications/${fast}/draft`, { headers });
  expect((await kept.json()).academic.current_level).toBe("Niveau dossier B");
});
