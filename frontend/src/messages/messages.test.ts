import { describe, expect, it } from "vitest";
import en from "./en.json";
import fr from "./fr.json";

function keys(obj: unknown, prefix = ""): string[] {
  if (typeof obj !== "object" || obj === null) return [prefix];
  return Object.entries(obj).flatMap(([k, v]) => keys(v, prefix ? `${prefix}.${k}` : k));
}

describe("traductions", () => {
  it("fr et en ont exactement les mêmes clés", () => {
    expect(keys(en).sort()).toEqual(keys(fr).sort());
  });
  it("aucune valeur vide", () => {
    for (const messages of [fr, en]) {
      for (const key of keys(messages)) {
        const value = key.split(".").reduce<unknown>((o, k) => (o as Record<string, unknown>)[k], messages);
        expect(String(value).trim(), key).not.toBe("");
      }
    }
  });
  it("les variables {…} sont identiques dans les deux langues", () => {
    // Variable ICU = {nom} ou {nom, plural…} ; « {Aucune permission} » (branche de pluriel) n'en est pas une.
    const vars = (s: string) => [...s.matchAll(/\{(\w+)\s*[,}]/g)].map((m) => m[1]).sort();
    for (const key of keys(fr)) {
      const get = (m: unknown) => String(key.split(".").reduce<unknown>((o, k) => (o as Record<string, unknown>)[k], m));
      expect(vars(get(en)), key).toEqual(vars(get(fr)));
    }
  });
  it("tous les codes d'erreur du backend ont un message", () => {
    const codes = [
      "auth_invalid_credentials", "auth_account_locked", "auth_2fa_invalid", "token_invalid", "access_escalation",
      "access_self", "role_system", "role_in_use", "role_name_taken", "membership_exists", "tenant_forbidden",
      "tenant_required", "not_authenticated", "permission_denied", "throttled", "validation_error",
    ];
    for (const c of codes) expect((fr.errors as Record<string, string>)[c], c).toBeTruthy();
  });
});
