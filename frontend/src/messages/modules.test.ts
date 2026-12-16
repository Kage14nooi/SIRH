import { describe, expect, it } from "vitest";
import { MESSAGE_MODULES } from "../i18n/modules";
import { KNOWN_KINDS, kindKey } from "../features/notifications/kinds";
import notificationsEn from "./modules/notifications.en.json";
import notificationsFr from "./modules/notifications.fr.json";

const load = async (mod: string, locale: "fr" | "en") => (await import(`./modules/${mod}.${locale}.json`)).default as unknown;

function keys(obj: unknown, prefix = ""): string[] {
  if (typeof obj !== "object" || obj === null) return [prefix];
  return Object.entries(obj).flatMap(([k, v]) => keys(v, prefix ? `${prefix}.${k}` : k));
}
const get = (m: unknown, key: string) => String(key.split(".").reduce<unknown>((o, k) => (o as Record<string, unknown>)[k], m));
const vars = (s: string) => [...s.matchAll(/\{(\w+)\s*[,}]/g)].map((m) => m[1]).sort();

describe("traductions des modules", () => {
  for (const mod of MESSAGE_MODULES) {
    it(`${mod} : mêmes clés, aucune valeur vide, mêmes variables en fr et en`, async () => {
      const [fr, en] = [await load(mod, "fr"), await load(mod, "en")];
      expect(keys(en).sort()).toEqual(keys(fr).sort());
      for (const key of keys(fr)) {
        expect(get(fr, key).trim(), `${mod}.fr ${key}`).not.toBe("");
        expect(get(en, key).trim(), `${mod}.en ${key}`).not.toBe("");
        expect(vars(get(en, key)), `${mod} ${key}`).toEqual(vars(get(fr, key)));
      }
    });
  }
  it("chaque type de notification connu a un texte en fr et en", () => {
    for (const kind of KNOWN_KINDS) {
      const k = kindKey(kind);
      expect((notificationsFr.notifications.kinds as Record<string, string>)[k], `fr ${k}`).toBeTruthy();
      expect((notificationsEn.notifications.kinds as Record<string, string>)[k], `en ${k}`).toBeTruthy();
    }
  });
});
