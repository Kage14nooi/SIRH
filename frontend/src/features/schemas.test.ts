import { describe, expect, it } from "vitest";
import { loginSchema, newPasswordSchema } from "./auth/schemas";
import { establishmentSchema, toEstablishmentInput } from "./company/schemas";
import { inviteSchema } from "./users/schemas";

const firstMessage = (r: { success: boolean; error?: { issues: { message: string }[] } }) =>
  r.success ? null : r.error?.issues[0]?.message;

describe("auth", () => {
  it("login exige e-mail valide et mot de passe", () => {
    expect(firstMessage(loginSchema.safeParse({ email: "", password: "x" }))).toBe("required");
    expect(firstMessage(loginSchema.safeParse({ email: "pas-un-mail", password: "x" }))).toBe("emailInvalid");
    expect(loginSchema.safeParse({ email: " a@b.co ", password: "x" }).success).toBe(true);
  });
  it("nouveau mot de passe : longueur et confirmation", () => {
    expect(firstMessage(newPasswordSchema.safeParse({ password: "court", confirm: "court" }))).toBe("passwordMin");
    expect(firstMessage(newPasswordSchema.safeParse({ password: "a-very-long-pass", confirm: "autre-chose-long" }))).toBe(
      "passwordMismatch",
    );
    expect(newPasswordSchema.safeParse({ password: "a-very-long-pass", confirm: "a-very-long-pass" }).success).toBe(true);
  });
});

describe("établissement", () => {
  const base = { code: "TNR", name: "Antananarivo", city: "", address: "", country_code: "", timezone: "" };
  it("accepte le minimum et convertit les vides en null", () => {
    const parsed = establishmentSchema.parse(base);
    expect(toEstablishmentInput(parsed)).toEqual({
      code: "TNR", name: "Antananarivo", city: null, address: null, country_code: null, timezone: null,
    });
  });
  it("normalise le code pays en majuscules et refuse un code invalide", () => {
    expect(toEstablishmentInput(establishmentSchema.parse({ ...base, country_code: "mg" })).country_code).toBe("MG");
    expect(establishmentSchema.safeParse({ ...base, country_code: "MGA" }).success).toBe(false);
  });
  it("refuse code ou nom vide", () => {
    expect(establishmentSchema.safeParse({ ...base, code: " " }).success).toBe(false);
    expect(establishmentSchema.safeParse({ ...base, name: "" }).success).toBe(false);
  });
});

describe("invitation", () => {
  it("convertit le rôle en nombre et rejette un rôle vide", () => {
    expect(inviteSchema.parse({ email: "a@b.co", role_id: "3", scope_type: "company" }).role_id).toBe(3);
    expect(inviteSchema.safeParse({ email: "a@b.co", role_id: "", scope_type: "company" }).success).toBe(false);
    expect(inviteSchema.safeParse({ email: "a@b.co", role_id: 1, scope_type: "establishment" }).success).toBe(false);
  });
});

import { passwordChangeSchema } from "./auth/schemas";

describe("changement de mot de passe", () => {
  const ok = { current_password: "ancien-mot-de-passe", new_password: "nouveau-mot-de-passe-solide", confirm: "nouveau-mot-de-passe-solide" };
  it("accepte un changement valide", () => expect(passwordChangeSchema.safeParse(ok).success).toBe(true));
  it("refuse un mot de passe trop court, différent de la confirmation, ou identique à l'actuel", () => {
    expect(passwordChangeSchema.safeParse({ ...ok, new_password: "court", confirm: "court" }).success).toBe(false);
    expect(passwordChangeSchema.safeParse({ ...ok, confirm: "autre-mot-de-passe-solide" }).success).toBe(false);
    const same = "meme-mot-de-passe-solide";
    expect(passwordChangeSchema.safeParse({ current_password: same, new_password: same, confirm: same }).success).toBe(false);
  });
});
