import { describe, expect, it } from "vitest";
import { findNavItem, NAV_ITEMS, PLANNED_SLUGS, visibleNav } from "./navigation";
import { can, canAny, PERM } from "./permissions";

describe("can / canAny", () => {
  it("une permission non détenue est refusée", () => {
    expect(can([], PERM.auditRead)).toBe(false);
    expect(can([PERM.auditRead], PERM.auditRead)).toBe(true);
  });
  it("sans permission requise, tout utilisateur connecté passe", () => {
    expect(can([], undefined)).toBe(true);
  });
  it("canAny accepte l'une des permissions", () => {
    expect(canAny([PERM.rolesRead], [PERM.auditRead, PERM.rolesRead])).toBe(true);
    expect(canAny([], [PERM.auditRead])).toBe(false);
  });
});

describe("navigation dynamique", () => {
  const keys = (perms: string[]) => visibleNav(perms).flatMap((g) => g.items.map((i) => i.key));

  it("sans permission : seulement les entrées ouvertes à tout utilisateur", () => {
    expect(keys([])).toEqual(["dashboard", "settings"]);
  });
  it("affiche les entrées d'administration selon les permissions détenues", () => {
    expect(keys([PERM.auditRead])).toContain("audit");
    expect(keys([PERM.auditRead])).not.toContain("roles");
    expect(keys([PERM.companyRead, PERM.rolesRead, PERM.membershipsRead])).toEqual(
      expect.arrayContaining(["company", "roles", "users"]),
    );
  });
  it("masque les modules encore planifiés et affiche ceux livrés (phase 2) selon les permissions", () => {
    const all = keys(Object.values(PERM));
    for (const planned of ["attendance", "payroll"]) {
      expect(all).not.toContain(planned);
    }
  });
  it("affiche organisation, employés et contrats selon leurs permissions", () => {
    expect(keys([])).not.toEqual(expect.arrayContaining(["organization", "employees", "contracts"]));
    expect(keys([PERM.departmentRead, PERM.employeeRead, PERM.contractRead])).toEqual(
      expect.arrayContaining(["organization", "employees", "contracts"]),
    );
  });
  it("n'expose aucun groupe vide", () => {
    expect(visibleNav([]).every((g) => g.items.length > 0)).toBe(true);
  });
  it("chaque entrée a une route unique", () => {
    const hrefs = NAV_ITEMS.map((i) => i.href);
    expect(new Set(hrefs).size).toBe(hrefs.length);
  });
  it("retrouve l'entrée active d'un sous-chemin", () => {
    expect(findNavItem("/company/x")?.key).toBe("company");
    expect(PLANNED_SLUGS).toContain("payroll");
  });
});

describe("navigation phase 3", () => {
  const items = (perms: string[]) => visibleNav(perms).flatMap((g) => g.items.map((i) => i.key));
  it("congés : visible avec le droit de poser une demande, page réelle (plus « planifiée »)", () => {
    expect(items([])).not.toContain("leaves");
    expect(items([PERM.leaveRequestCreate])).toContain("leaves");
    expect(NAV_ITEMS.find((i) => i.key === "leaves")?.status).toBe("available");
    expect(PLANNED_SLUGS).not.toContain("leaves");
  });
  it("approbations : visibles avec le droit de traiter les tâches", () => {
    expect(items([])).not.toContain("workflows");
    expect(items([PERM.workflowTaskAct])).toContain("workflows");
    expect(PLANNED_SLUGS).not.toContain("workflows");
  });
});
