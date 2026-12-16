import { expect, test } from "@playwright/test";
import { ADMIN, login, VIEWER } from "./helpers";

test("une page protégée redirige vers la connexion avec retour prévu", async ({ page }) => {
  await page.goto("/users");
  await expect(page).toHaveURL(/\/login\?next=%2Fusers/);
});

test("identifiants invalides : message d'erreur, pas de connexion", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Adresse e-mail").fill(ADMIN);
  await page.getByLabel("Mot de passe").fill("mauvais-mot-de-passe");
  await page.getByRole("button", { name: "Se connecter" }).click();
  // (pas getByRole("alert") : l'annonceur de routes de Next porte aussi ce rôle en permanence)
  await expect(page.getByText("Identifiants invalides.")).toBeVisible();
  await expect(page).toHaveURL(/\/login/);
});

test("validation du formulaire côté client", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "Se connecter" }).click();
  await expect(page.getByText("Ce champ est obligatoire.").first()).toBeVisible();
});

test("administrateur : tableau de bord et navigation complète", async ({ page }) => {
  await login(page, ADMIN);
  await expect(page.getByRole("heading", { name: /Bonjour Aina/ })).toBeVisible();
  const nav = page.getByRole("navigation", { name: "Navigation principale" });
  for (const label of ["Tableau de bord", "Entreprise", "Organisation", "Employés", "Contrats", "Utilisateurs", "Rôles et permissions", "Journal d'audit", "Paramètres"]) {
    await expect(nav.getByRole("link", { name: label })).toBeVisible();
  }
  // Organisation, employés et contrats ont leur interface (phase 2). Modules sans serveur (congés, workflows) : absents. La paie a un backend (l'admin en détient les permissions) mais
  // pas encore d'interface : elle apparaît avec une page d'attente honnête, jamais avec de fausses données.
  for (const absent of ["Congés", "Workflows"]) {
    await expect(nav.getByRole("link", { name: absent })).toHaveCount(0);
  }
  await nav.getByRole("link", { name: "Paie" }).click();
  await expect(page.getByText("Module en cours de conception")).toBeVisible();
  await expect(page.getByText(/pas encore développée/)).toBeVisible();
});

test("lecteur (permission unique) : la navigation est restreinte et l'API refuse le reste", async ({ page }) => {
  await login(page, VIEWER);
  const nav = page.getByRole("navigation", { name: "Navigation principale" });
  await expect(nav.getByRole("link", { name: "Entreprise" })).toBeVisible();
  await expect(nav.getByRole("link", { name: "Utilisateurs" })).toHaveCount(0);
  await expect(nav.getByRole("link", { name: "Journal d'audit" })).toHaveCount(0);

  // Accès direct à une page interdite : l'interface l'indique…
  await page.goto("/audit");
  await expect(page.getByRole("heading", { name: "Accès non autorisé" })).toBeVisible();
  // …et surtout le BACKEND refuse (le masquage n'est pas une protection).
  const status = await page.evaluate(async () => {
    const company = document.cookie.split("; ").find((c) => c.startsWith("active_company="))?.split("=")[1] ?? "";
    const r = await fetch("/api/v1/audit/", { headers: { "X-Company-Id": company } });
    return r.status;
  });
  expect(status).toBe(403);
});

test("déconnexion : retour à la connexion et session fermée", async ({ page }) => {
  await login(page, ADMIN);
  await page.getByRole("button", { name: "Menu utilisateur" }).click();
  await page.getByRole("menuitem", { name: "Se déconnecter" }).click();
  await expect(page).toHaveURL(/\/login/);
  const status = await page.evaluate(async () => (await fetch("/api/v1/me/")).status);
  expect([401, 403]).toContain(status);
});

test("mot de passe oublié : réponse identique pour un compte inconnu", async ({ page }) => {
  await page.goto("/forgot-password");
  await page.getByLabel("Adresse e-mail").fill("personne@inconnu.test");
  await page.getByRole("button", { name: "Envoyer le lien" }).click();
  await expect(page.getByText("Demande enregistrée")).toBeVisible();
});

test("changement de langue", async ({ page }) => {
  await login(page, ADMIN);
  await page.goto("/settings");
  await page.getByLabel("Langue de l'interface").selectOption("en");
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  await page.getByLabel("Interface language").selectOption("fr");
  await expect(page.getByRole("heading", { name: "Paramètres" })).toBeVisible();
});

test("paramètres de sécurité : la session courante est listée, le formulaire de mot de passe valide côté client", async ({ page }) => {
  await login(page, ADMIN);
  await page.goto("/settings");
  const sessions = page.getByRole("heading", { name: "Sessions actives" }).locator("xpath=ancestor::div[contains(@class,'rounded-lg')][1]");
  await expect(sessions.getByText("Cette session")).toBeVisible();
  await expect(sessions.getByRole("button", { name: "Déconnecter toutes les autres sessions" })).toBeVisible();

  // Aucun envoi réel (le mot de passe de démonstration ne doit pas changer) : validation locale uniquement.
  await page.getByLabel("Mot de passe actuel").fill("x");
  await page.getByLabel("Nouveau mot de passe", { exact: true }).fill("court");
  await page.getByLabel("Confirmer le nouveau mot de passe").fill("autre");
  await page.getByRole("button", { name: "Changer le mot de passe" }).click();
  await expect(page.getByText("12 caractères minimum.")).toBeVisible();
});
