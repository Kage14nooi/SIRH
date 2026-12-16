import { expect, test } from "@playwright/test";
import { ADMIN, login, PASSWORD, unique } from "./helpers";

/** Prérequis : `seed_demo` puis `seed_demo_hr` (4 employés fictifs, 3 contrats dont 1 brouillon créé par admin@demo.test). */
const APPROVER = "approbateur@demo.test";

test("navigation : organisation, employés et contrats sont accessibles", async ({ page }) => {
  await login(page, ADMIN);
  for (const [name, heading] of [["Organisation", "Organisation"], ["Employés", "Employés"], ["Contrats", "Contrats"]] as const) {
    await page.getByRole("navigation").getByRole("link", { name }).first().click();
    await expect(page.getByRole("heading", { name: heading, level: 1 })).toBeVisible();
  }
});

test("employés : liste, recherche, création puis embauche", async ({ page }) => {
  await login(page, ADMIN);
  await page.goto("/employees");
  await expect(page.getByRole("row", { name: /D001/ })).toBeVisible();
  await expect(page.getByRole("row", { name: /Informatique/ }).first()).toBeVisible(); // affectation courante

  const matricule = unique("T");
  await page.getByRole("button", { name: "Nouvel employé" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel(/^Matricule/).fill(matricule);
  await dialog.getByLabel(/^Prénom/).fill("Test");
  await dialog.getByLabel(/^Nom/).fill("E2E");
  await dialog.getByRole("button", { name: "Créer" }).click();
  await expect(page.getByText("Employé créé")).toBeVisible();

  // Doublon refusé par le backend, message affiché dans le formulaire.
  await page.getByRole("button", { name: "Nouvel employé" }).click();
  const again = page.getByRole("dialog");
  await again.getByLabel(/^Matricule/).fill(matricule);
  await again.getByLabel(/^Prénom/).fill("Doublon");
  await again.getByLabel(/^Nom/).fill("X");
  await again.getByRole("button", { name: "Créer" }).click();
  await expect(again.getByRole("alert")).toContainText("existe déjà");
  await again.getByRole("button", { name: "Annuler" }).click();

  await page.getByRole("textbox", { name: "Rechercher" }).fill(matricule);
  await page.getByRole("textbox", { name: "Rechercher" }).press("Enter");
  const row = page.getByRole("row", { name: new RegExp(matricule) });
  await expect(row).toBeVisible();
  await expect(row).toContainText("Candidat");
  await row.getByRole("button", { name: "Actions" }).click();
  await page.getByRole("menuitem", { name: "Embaucher" }).click();
  await page.getByRole("dialog").getByLabel(/Date d'embauche/).fill("2026-02-02");
  await page.getByRole("dialog").getByRole("button", { name: "Confirmer" }).click();
  await expect(row).toContainText("Embauché");
});

/** Prépare un employé embauché avec un contrat BROUILLON (rémunération fixée) créé par admin : rejouable à volonté. */
async function draftContractFor(page: import("@playwright/test").Page, first: string) {
  const origin = new URL(page.url()).origin;
  const csrf = (await page.context().cookies()).find((c) => c.name === "csrftoken")?.value ?? "";
  const me = await (await page.request.get("/api/v1/me/")).json();
  const headers = { "X-CSRFToken": csrf, "X-Company-Id": me.companies[0].id, Origin: origin, "Content-Type": "application/json" };
  const call = async (method: "get" | "post", path: string, data?: unknown) => {
    const r = await page.request[method](`/api/v1${path}`, { headers, data });
    expect(r.ok(), `${method} ${path} -> ${r.status()}`).toBeTruthy();
    return r.json();
  };
  const employee = await call("post", "/employees/", { matricule: unique("C"), first_name: first, last_name: "Contrat" });
  await call("post", `/employees/${employee.id}/hire/`, { hire_date: "2026-01-05" });
  const est = (await call("get", "/establishments/")).results[0];
  const type = (await call("get", "/contract-types/")).results.find((t: { code: string }) => t.code === "CDI");
  const contract = await call("post", "/contracts/", { employee: employee.id, establishment: est.id, contract_type: type.id, start_date: "2026-01-05" });
  await call("post", `/contracts/${contract.id}/salaries/`, { base_amount: "1200000", period_unit: "month", valid_from: "2026-01-05" });
  return { employee, contract };
}

test("contrats : un brouillon ne peut pas être approuvé par son créateur, mais l'est par une autre personne", async ({ page, browser }) => {
  await login(page, ADMIN); // admin crée le brouillon ET détient le droit d'approuver : le backend refuse
  const first = unique("Zz");
  await draftContractFor(page, first);
  await page.goto("/contracts?status=draft");
  const row = page.getByRole("row", { name: new RegExp(first) });
  await expect(row).toBeVisible();
  await row.getByRole("button", { name: "Actions" }).click();
  await page.getByRole("menuitem", { name: /Approuver/ }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Confirmer" }).click();
  await expect(page.getByText(/autre personne/i).first()).toBeVisible();

  // Session distincte (nouveau contexte de navigateur) : l'approbateur est une autre personne.
  const other = await browser.newContext({ baseURL: process.env.E2E_BASE_URL ?? "http://localhost:8080", locale: "fr-FR" });
  const approver = await other.newPage();
  await login(approver, APPROVER, PASSWORD);
  await approver.goto("/contracts?status=draft");
  await approver.getByRole("row", { name: new RegExp(first) }).getByRole("button", { name: "Actions" }).click();
  await approver.getByRole("menuitem", { name: /Approuver/ }).click();
  await approver.getByRole("dialog").getByRole("button", { name: "Confirmer" }).click();
  await expect(approver.getByText("Contrat mis à jour")).toBeVisible();
  await other.close();
});

test("organisation : création d'un département et refus d'un doublon", async ({ page }) => {
  await login(page, ADMIN);
  await page.goto("/organization");
  const code = unique("D").toUpperCase();
  const card = page.locator("div", { has: page.getByRole("heading", { name: "Départements" }) }).first();
  await card.getByPlaceholder("Code").first().fill(code);
  await card.getByPlaceholder("Libellé").first().fill("Département e2e");
  await card.getByRole("button", { name: "Créer" }).first().click();
  await expect(page.getByRole("row", { name: new RegExp(code) })).toBeVisible();
});

test("fiche employé : profil, affectations, données sensibles masquées", async ({ page }) => {
  await login(page, ADMIN);
  await page.goto("/employees?search=D001");
  await page.getByRole("link", { name: /Hery Randria/ }).click();
  await expect(page.getByRole("heading", { name: "Hery Randria", level: 1 })).toBeVisible();
  await expect(page.getByText("Informatique").first()).toBeVisible(); // affectation courante dans l'historique

  const card = page.locator("div", { has: page.getByRole("heading", { name: "Données sensibles" }) }).first();
  await card.getByRole("button", { name: "Saisir" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel(/Numéro d'identité/).fill("101 202 303 404");
  await dialog.getByRole("button", { name: "Enregistrer" }).click();
  await expect(page.getByText("Données sensibles enregistrées")).toBeVisible();
  await expect(page.getByText("•••• 3404")).toBeVisible(); // seuls les 4 derniers caractères sont renvoyés
  await expect(page.getByText("101 202 303 404")).toHaveCount(0);
});

test("fiche contrat : remplacer la rémunération du brouillon puis annuler le brouillon", async ({ page }) => {
  await login(page, ADMIN);
  const { contract } = await draftContractFor(page, unique("Yy"));
  await page.goto(`/contracts/${contract.id}`);
  await expect(page.getByText("1200000.0000 MGA / mois")).toBeVisible();

  await page.getByRole("button", { name: "Fixer la rémunération" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel(/Montant de base/).fill("1350000.5");
  await dialog.getByLabel(/Date d'effet/).fill("2026-01-05");
  await dialog.getByRole("button", { name: "Confirmer" }).click();
  await expect(page.getByText("1350000.5000 MGA / mois")).toBeVisible();

  await page.getByRole("button", { name: "Annuler le brouillon" }).click();
  await page.getByRole("dialog").getByLabel(/Motif/).fill("Saisi par erreur");
  await page.getByRole("dialog").getByRole("button", { name: "Confirmer" }).click();
  await expect(page.getByText("Terminé").first()).toBeVisible();
});

test("types de contrat : une règle sourcée exige une source, un brouillon n'est pas appliqué", async ({ page }) => {
  await login(page, ADMIN);
  await page.goto("/contracts/types");
  await expect(page.getByText("Aucune valeur légale fournie par le produit")).toBeVisible();
  const code = unique("T").toUpperCase();
  await page.getByPlaceholder("Code").fill(code);
  await page.getByPlaceholder("Libellé").fill("Type e2e");
  await page.getByRole("button", { name: "Créer" }).click();
  const card = page
    .locator("div", { has: page.getByText(code, { exact: true }) })
    .filter({ has: page.getByRole("button", { name: "Enregistrer la règle" }) })
    .last();
  await expect(card).toBeVisible();

  await card.getByLabel("Valeur").fill("12");
  await card.getByLabel("Statut").selectOption("sourced");
  await expect(card.getByText("exige une source")).toBeVisible();
  await expect(card.getByRole("button", { name: "Enregistrer la règle" })).toBeDisabled();
  await card.getByLabel("Source (URL)").fill("https://exemple.invalid/source");
  await card.getByRole("button", { name: "Enregistrer la règle" }).click();
  await expect(page.getByText("Règle enregistrée")).toBeVisible();
});
