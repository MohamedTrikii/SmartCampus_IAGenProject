import { existsSync } from "node:fs";
import path from "node:path";
import { defineConfig } from "@playwright/test";

// Tests de parcours (SA-101) : vrai frontend compilé + vrai backend ; seuls le LLM et les embeddings sont simulés.
// Mode d'emploi : docs/tests-parcours.md
const FRONTEND = "http://localhost:3100";
const BACKEND = "http://localhost:8100";
const venv = ["Scripts/python.exe", "bin/python"].map((p) => path.join(__dirname, "../backend/.venv", p)).find(existsSync);
const python = process.env.E2E_PYTHON ?? venv ?? "python";

export default defineConfig({
  testDir: "./e2e",
  testMatch: "*.e2e.ts",
  workers: 1, // une seule base pour tous les parcours
  timeout: 90_000,
  expect: { timeout: 10_000 },
  forbidOnly: !!process.env.CI,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: FRONTEND,
    locale: "fr-FR",
    timezoneId: "Africa/Tunis",
    channel: process.env.E2E_CHANNEL || undefined, // ex. msedge : pas de navigateur à télécharger
    viewport: { width: 1200, height: 900 },
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: [
    {
      command: `"${python}" tests/e2e/serveur.py`,
      cwd: path.join(__dirname, "../backend"),
      url: `${BACKEND}/api/v1/programs`,
      env: { E2E_FRONTEND_URL: FRONTEND, E2E_BACKEND_PORT: "8100", PYTHONIOENCODING: "utf-8" },
      timeout: 90_000,
    },
    {
      command: "npm run build && npx next start -p 3100",
      url: FRONTEND,
      env: { NEXT_PUBLIC_API_URL: `${BACKEND}/api/v1` },
      timeout: 240_000,
    },
  ],
});
