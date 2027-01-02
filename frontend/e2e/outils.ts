import { APIRequestContext, Browser, expect, Page } from "@playwright/test";

export const API = "http://localhost:8100/api/v1";
export const ADMIN = { email: "admin@smartcampus.local", password: "Admin123!" }; // compte du backend de test
export const PASSWORD = "motdepasse1";
type Account = { email: string; password: string };

async function headers(request: APIRequestContext, account: Account) {
  const r = await request.post(`${API}/auth/login`, { form: { username: account.email, password: account.password } });
  expect(r.ok(), await r.text()).toBeTruthy();
  return { Authorization: `Bearer ${(await r.json()).access_token}` };
}

/** Compte créé par l'API : candidat, ou autre rôle donné par l'administrateur. */
export async function createAccount(request: APIRequestContext, email: string, fullName: string, role?: string) {
  const r = await request.post(`${API}/auth/register`, { data: { email, password: PASSWORD, full_name: fullName } });
  expect(r.ok(), await r.text()).toBeTruthy();
  if (role) {
    const changed = await request.patch(`${API}/users/${(await r.json()).id}/role`, {
      data: { role }, headers: await headers(request, ADMIN),
    });
    expect(changed.ok(), await changed.text()).toBeTruthy();
  }
  return { email, password: PASSWORD };
}

/** Créneau libre dans `days` jours, créé par le responsable d'entretien. */
export async function createSlot(request: APIRequestContext, interviewer: Account, days: number, location: string) {
  const start = new Date(Date.now() + days * 86_400_000);
  start.setUTCHours(9, 0, 0, 0);
  const r = await request.post(`${API}/availability-slots`, {
    data: { starts_at: start.toISOString(), ends_at: new Date(start.getTime() + 30 * 60_000).toISOString(), location },
    headers: await headers(request, interviewer),
  });
  expect(r.ok(), await r.text()).toBeTruthy();
}

export async function addChoiceQuestion(request: APIRequestContext, program: string) {
  const r = await request.post(`${API}/programs/${program}/question-bank`, {
    data: {
      dimension: "connaissances", question_type: "choix_unique", difficulty: "facile", max_score: "4", criteria: [],
      prompt: "Question fictive : quel outil permet de versionner le code source ?", options: ["Git", "HTTP", "DNS"],
      reference_answers: [{ answer_text: "Git", is_correct: true }, { answer_text: "HTTP", is_correct: false }],
    },
    headers: await headers(request, ADMIN),
  });
  expect(r.ok(), await r.text()).toBeTruthy();
}

/** Nouvelle fenêtre (stockage séparé), connectée par la page de connexion. */
export async function openAs(browser: Browser, account: Account): Promise<Page> {
  const page = await (await browser.newContext()).newPage();
  await page.goto("/connexion");
  await page.getByLabel("Email").fill(account.email);
  await page.getByLabel("Mot de passe").fill(account.password);
  await page.getByRole("button", { name: "Se connecter", exact: true }).click();
  await expect(page.getByRole("button", { name: "Déconnexion" })).toBeVisible();
  return page;
}

/** Envoie un message dans le chat et attend la réponse. Renvoie la dernière bulle de l'assistant. */
export async function ask(page: Page, message: string) {
  const answers = page.locator(".bubble.assistant:not(.typing)");
  const before = await answers.count();
  await page.getByLabel("Message", { exact: true }).fill(message);
  await page.getByRole("button", { name: "Envoyer" }).click();
  await expect(answers).toHaveCount(before + 1);
  return answers.last();
}

/** Captures du rapport versionné (docs/tests-parcours.md), seulement avec E2E_CAPTURES=1. */
export async function capture(page: Page, name: string) {
  if (process.env.E2E_CAPTURES) await page.screenshot({ path: `../docs/tests-parcours/${name}.png`, fullPage: true });
}

/** PDF minimal d'une page, avec du vrai texte (sans accent ni parenthèse). */
export function makePdf(text: string): Buffer {
  const stream = `BT /F1 10 Tf 40 800 Td (${text}) Tj ET`;
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
    `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`,
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
  ];
  let out = "%PDF-1.4\n";
  const offsets = objects.map((body, i) => {
    const offset = out.length;
    out += `${i + 1} 0 obj\n${body}\nendobj\n`;
    return offset;
  });
  const xref = out.length;
  out += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  out += offsets.map((o) => `${String(o).padStart(10, "0")} 00000 n \n`).join("");
  out += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  return Buffer.from(out, "latin1");
}
