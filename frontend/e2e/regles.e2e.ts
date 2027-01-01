import { expect, test } from "@playwright/test";
import { ADMIN, API, openAs } from "./outils";

test("une condition lue sur le site ne sert à l'orientation qu'après validation par un responsable", async ({ browser, page, request }) => {
  const { access_token } = await (
    await request.post(`${API}/auth/login`, { form: { username: ADMIN.email, password: ADMIN.password } })
  ).json();
  const name = "Licence fictive des règles";
  const created = await request.post(`${API}/programs`, {
    headers: { Authorization: `Bearer ${access_token}` },
    data: {
      code: "ISB-E2E-REGLES", institution_code: "ISB", level: "licence", name, source_url: "https://exemple.tn/licence/",
      requirements: [{ bac_sections: ["Mathématiques"], notes: "BAC (Math)" }],
    },
  });
  expect(created.ok(), await created.text()).toBeTruthy();

  const evaluate = async (section: string) => {
    await page.goto("/orientation");
    await page.getByLabel(/Section du bac/).fill(section);
    await page.getByRole("button", { name: "Voir mes formations" }).click();
    await expect(page.getByText(name)).toBeVisible();
  };
  await evaluate("Mathématiques");
  await expect(page.getByRole("heading", { name: /Accessibles avec votre profil/ })).toHaveCount(0);

  const admin = await openAs(browser, ADMIN);
  await admin.goto("/gestion/regles");
  const proposal = admin.getByRole("article", { name, exact: true });
  await expect(proposal.getByText("Section du bac parmi : Mathématiques")).toBeVisible();
  await proposal.getByRole("button", { name: "Valider et publier" }).click();
  await expect(admin.getByText(`Règle publiée pour ${name}.`)).toBeVisible();
  await expect(proposal).toHaveCount(0);

  await evaluate("Mathématiques");
  await expect(page.getByRole("heading", { name: /Accessibles avec votre profil/ })).toBeVisible();

  // la base est commune à tous les parcours : on remet l'orientation dans son état de départ
  await admin.getByRole("article", { name: `Bac accepté : ${name}` }).getByRole("button", { name: "Désactiver" }).click();
  await expect(admin.getByText(/^Règle désactivée/)).toBeVisible();
});
