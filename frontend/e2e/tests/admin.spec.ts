import { expect, test } from "@playwright/test";
import { ADMIN, login, unique } from "./helpers";

test.beforeEach(async ({ page }) => {
  await login(page, ADMIN);
});

test("créer un établissement, le retrouver par recherche, refuser un doublon", async ({ page }) => {
  const code = unique("E");
  await page.goto("/company");
  await expect(page.getByRole("heading", { name: "Demo SARL" })).toBeVisible();

  await page.getByRole("button", { name: "Nouvel établissement" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel(/^Code/).fill(code);
  await dialog.getByLabel(/^Nom/).fill("Site de test");
  await dialog.getByRole("button", { name: "Créer" }).click();
  await expect(page.getByText("Établissement créé.")).toBeVisible();

  await page.getByRole("searchbox", { name: "Rechercher" }).fill(code);
  await expect(page.getByRole("row", { name: new RegExp(code) })).toBeVisible();
  await expect(page).toHaveURL(new RegExp(`search=${code}`)); // état de table dans l'URL

  // Doublon : erreur du backend affichée dans le formulaire.
  await page.getByRole("button", { name: "Nouvel établissement" }).click();
  const again = page.getByRole("dialog");
  await again.getByLabel(/^Code/).fill(code);
  await again.getByLabel(/^Nom/).fill("Doublon");
  await again.getByRole("button", { name: "Créer" }).click();
  await expect(again.getByRole("alert")).toContainText("existe déjà");
});

test("validation client du formulaire d'établissement", async ({ page }) => {
  await page.goto("/company");
  await page.getByRole("button", { name: "Nouvel établissement" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Créer" }).click();
  await expect(dialog.getByText("Ce champ est obligatoire.").first()).toBeVisible();
  await dialog.getByLabel(/^Code/).fill(unique("V"));
  await dialog.getByLabel(/^Nom/).fill("X");
  // Le champ est limité à 2 caractères ; « 1! » n'est pas un code pays (2 lettres) : refusé AVANT tout appel d'API.
  await dialog.getByLabel("Pays", { exact: true }).fill("1!");
  await dialog.getByRole("button", { name: "Créer" }).click();
  await expect(dialog.getByText(/Code pays sur 2 lettres/)).toBeVisible();
});

test("pagination et tri serveur de la table", async ({ page }) => {
  await page.goto("/company?page_size=10");
  await page.getByRole("button", { name: /^Code/ }).click();
  await expect(page).toHaveURL(/ordering=-?code/);
  await expect(page.getByText(/Page \d+ sur \d+/)).toBeVisible();
});

test("créer un rôle puis le supprimer", async ({ page }) => {
  const name = unique("Role ");
  await page.goto("/roles");
  await page.getByRole("button", { name: "Nouveau rôle" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel(/^Nom du rôle/).fill(name);
  await dialog.getByLabel("Consulter les rôles").check();
  await dialog.getByRole("button", { name: "Enregistrer" }).click();
  await expect(page.getByText("Rôle créé.")).toBeVisible();
  await expect(page.getByRole("heading", { name })).toBeVisible();

  await page.getByRole("button", { name: `Supprimer ${name}` }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Supprimer" }).click();
  await expect(page.getByText("Rôle supprimé.")).toBeVisible();
});

test("inviter un utilisateur puis suspendre son accès", async ({ page }) => {
  const email = `${unique("inv")}@demo.test`;
  await page.goto("/users");
  await page.getByRole("button", { name: "Inviter un utilisateur" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel(/^E-mail/).fill(email);
  await dialog.getByLabel(/^Rôle/).selectOption({ label: "Employé" });
  await dialog.getByRole("button", { name: "Envoyer l'invitation" }).click();
  await expect(page.getByText(`Invitation envoyée à ${email}.`)).toBeVisible();

  const row = page.getByRole("row", { name: new RegExp(email) });
  await expect(row).toContainText("Invité");
  await row.getByRole("button", { name: "Actions" }).click();
  await page.getByRole("menuitem", { name: "Révoquer" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Confirmer" }).click();
  await expect(page.getByText("Accès mis à jour.")).toBeVisible();
  await expect(row).toContainText("Révoqué");
});

test("le journal d'audit reflète les actions", async ({ page }) => {
  await page.goto("/audit");
  await expect(page.getByRole("row").nth(1)).toBeVisible();
  await page.getByRole("searchbox", { name: "Action" }).fill("establishment.created");
  await expect(page.getByRole("cell", { name: "establishment.created" }).first()).toBeVisible();
});

test("navigation mobile : le tiroir s'ouvre et mène à la page", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  await page.goto("/dashboard");
  await page.getByRole("button", { name: "Ouvrir le menu" }).click();
  await page.getByRole("dialog").getByRole("link", { name: "Utilisateurs" }).click();
  await expect(page).toHaveURL(/\/users/);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  expect(overflow).toBe(false); // aucun défilement horizontal de la page
});
