import { describe, expect, it } from "vitest";
import { nextOrdering } from "@/components/data-table/use-table-params";
import { safeNext } from "./forms";

describe("safeNext (anti open-redirect)", () => {
  it("accepte les chemins internes", () => {
    expect(safeNext("/company?page=2")).toBe("/company?page=2");
  });
  it.each(["https://evil.test", "//evil.test", "/\\evil.test", "javascript:alert(1)", "", null, undefined])(
    "refuse %s",
    (value) => {
      expect(safeNext(value)).toBe("/dashboard");
    },
  );
});

describe("nextOrdering", () => {
  it("alterne croissant, décroissant, aucun", () => {
    expect(nextOrdering("", "code")).toBe("code");
    expect(nextOrdering("code", "code")).toBe("-code");
    expect(nextOrdering("-code", "code")).toBe("");
    expect(nextOrdering("name", "code")).toBe("code");
  });
});

import { tokenFromHash } from "./forms";

describe("tokenFromHash", () => {
  const good = "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-abc";
  it("lit un jeton dans le fragment", () => {
    expect(tokenFromHash(`#token=${good}`)).toBe(good);
  });
  it.each(["", "#", "#token=", "#token=court", "#token=abc def ghijklmnopqrs", "#other=" + "a".repeat(30), "?token=" + "a".repeat(30), "#token=<script>alert(1)</script>"])(
    "refuse %s",
    (value) => expect(tokenFromHash(value)).toBe(""),
  );
});
