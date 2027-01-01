import { expect, Page, test } from "@playwright/test";
import { canSee, PAGES } from "../src/lib/navigation";
import { ADMIN, createAccount, openAs } from "./outils";

const ROLES = ["admin", "direction", "academic_iit", "academic_isb", "interviewer", "candidate"] as const;

/** Textes trop pâles (WCAG AA : contraste d'au moins 4,5, ou 3 pour un grand texte), hors éléments désactivés. */
function paleTexts() {
  type Rgba = [number, number, number, number];
  const parse = (color: string): Rgba => {
    const [r, g, b, a = 1] = (color.match(/[\d.]+/g) ?? ["0", "0", "0", "0"]).map(Number);
    return [r, g, b, a];
  };
  const over = (top: Rgba, under: Rgba): Rgba =>
    [0, 1, 2].map((i) => top[i] * top[3] + under[i] * (1 - top[3])).concat(1) as Rgba;
  const luminance = (c: Rgba) => {
    const [r, g, b] = c.slice(0, 3).map((v) => (v / 255 <= 0.03928 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const found = new Set<string>();
  for (const el of Array.from(document.querySelectorAll<HTMLElement>("body *"))) {
    const text = Array.from(el.childNodes).filter((n) => n.nodeType === 3).map((n) => n.textContent?.trim()).join(" ").trim();
    if (!text || !el.checkVisibility() || el.closest(":disabled, [aria-disabled=true]")) continue;
    let background: Rgba = [255, 255, 255, 1];
    const parents: HTMLElement[] = [];
    for (let p: HTMLElement | null = el; p; p = p.parentElement) parents.unshift(p);
    for (const p of parents) background = over(parse(getComputedStyle(p).backgroundColor), background);
    const style = getComputedStyle(el);
    const [light, dark] = [luminance(over(parse(style.color), background)), luminance(background)].sort((a, b) => b - a);
    const ratio = (light + 0.05) / (dark + 0.05);
    const size = parseFloat(style.fontSize);
    const large = size >= 24 || (size >= 18.66 && Number(style.fontWeight) >= 700);
    if (ratio < (large ? 3 : 4.5)) found.add(`« ${text.slice(0, 40)} » contraste ${ratio.toFixed(2)}`);
  }
  return Array.from(found);
}

/** Ouvre chaque page permise et relève tout ce qui ne va pas : requête refusée, erreur, débordement, texte pâle. */
async function problems(page: Page, role: string | null) {
  const found: string[] = [];
  let current = "";
  page.on("response", (r) => {
    if (r.url().includes("/api/v1/") && r.status() >= 400) found.push(`${current} : ${r.status()} ${r.url()}`);
  });
  page.on("pageerror", (e) => found.push(`${current} : ${e.message}`));
  for (const { href, audience } of PAGES.filter((p) => canSee(p.audience, role))) {
    current = href;
    await page.goto(href, { waitUntil: "networkidle" });
    await expect(page.getByText("Chargement…"), href).toHaveCount(0);
    await expect(page.locator("main h1").first(), href).toBeVisible();
    for (const alert of await page.locator("main .error:visible, main [role=alert]:visible").allInnerTexts())
      found.push(`${href} : « ${alert} »`);
    for (const pale of await page.evaluate(paleTexts)) found.push(`${href} : ${pale}`);
    for (const width of [1200, 375]) {
      await page.setViewportSize({ width, height: 800 });
      const extra = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      if (extra > 0) found.push(`${href} : déborde de ${extra} px à ${width} px de large`);
    }
  }
  return found;
}

test("visiteur : chaque écran s'ouvre sans erreur, aussi sur mobile", async ({ page }) => {
  expect(await problems(page, null)).toEqual([]);
});

for (const role of ROLES) {
  test(`${role} : chaque écran permis s'ouvre sans erreur, aussi sur mobile`, async ({ browser, request }) => {
    const account = role === "admin" ? ADMIN
      : await createAccount(request, `ecrans.${role.replace("_", "-")}.adresse.assez.longue@exemple.tn`, "Compte Fictif", role === "candidate" ? undefined : role);
    expect(await problems(await openAs(browser, account), role)).toEqual([]);
  });
}
