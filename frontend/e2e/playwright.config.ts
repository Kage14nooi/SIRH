import { defineConfig, devices } from "@playwright/test";

/** Tests de bout en bout contre la pile complète (Nginx → Next + Django + MySQL).
 *  Prérequis : `docker compose up` et `python manage.py seed_demo --password …`.
 *  Variables : E2E_BASE_URL, E2E_PASSWORD. */
export default defineConfig({
  testDir: "./tests",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:8080",
    locale: "fr-FR",
    screenshot: "only-on-failure",
    trace: "off",
  },
  projects: [{ name: "desktop", use: { ...devices["Desktop Chrome"] } }],
});
