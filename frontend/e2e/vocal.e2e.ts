import { expect, test } from "@playwright/test";

// micro simulé par le navigateur : l'enregistrement est réel (webm), la transcription est simulée par le backend de test
test.use({
  launchOptions: { args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"] },
});

test("message vocal : la transcription est relue et corrigée avant l'envoi, et un enregistrement peut être annulé", async ({ page }) => {
  await page.goto("/");
  const message = page.getByLabel("Message", { exact: true });
  await message.fill("Bonjour,");

  // annulé : rien n'est transcrit, le texte écrit reste
  let transcriptions = 0;
  page.on("request", (r) => (transcriptions += r.url().endsWith("/chat/audio/transcribe") ? 1 : 0));
  await page.getByRole("button", { name: "Dicter un message" }).click();
  await expect(page.getByText("0:01")).toBeVisible();
  await page.getByRole("button", { name: "Annuler l'enregistrement" }).click();
  await expect(page.getByRole("button", { name: "Dicter un message" })).toBeEnabled();
  expect(transcriptions).toBe(0);

  await page.getByRole("button", { name: "Dicter un message" }).click();
  await expect(page.getByText("0:01")).toBeVisible();
  await page.getByRole("button", { name: "Terminer" }).click();
  await expect(message).toHaveValue("Bonjour, je cherche une licence en informatique");
  await expect(page.getByText("Relisez et corrigez la transcription")).toBeVisible();
  await expect(page.locator(".bubble.user")).toHaveCount(0); // rien n'est parti tout seul

  await page.setViewportSize({ width: 375, height: 700 });
  await message.press("End");
  await message.pressSequentially(" ou en gestion, à Sfax");
  expect(await message.evaluate((field) => field.scrollHeight - field.clientHeight)).toBeLessThanOrEqual(1); // rien de coupé

  await message.fill("Bonjour, je cherche une licence en gestion");
  const sent = page.waitForRequest((r) => r.url().endsWith("/chat/messages") && r.method() === "POST");
  await message.press("Enter");
  expect((await sent).postDataJSON()).toMatchObject({ message: "Bonjour, je cherche une licence en gestion", input_mode: "audio" });
  await expect(page.locator(".bubble.user")).toHaveText("Bonjour, je cherche une licence en gestion");
  await expect(page.getByText("Relisez et corrigez la transcription")).toHaveCount(0);
});

test("message vocal : pas de micro affiché quand le serveur ne l'active pas", async ({ page }) => {
  await page.route("**/api/v1/chat/audio", (route) => route.fulfill({ json: { enabled: false, max_seconds: 60 } }));
  const status = page.waitForResponse("**/api/v1/chat/audio");
  await page.goto("/");
  await status;
  await expect(page.getByRole("button", { name: "Envoyer" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Dicter un message" })).toHaveCount(0);
});
