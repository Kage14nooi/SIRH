import { cookies } from "next/headers";
import { getRequestConfig } from "next-intl/server";
import { DEFAULT_LOCALE, isLocale, LOCALE_COOKIE } from "./config";
import { MESSAGE_MODULES } from "./modules";

/** Langue par cookie (pas de préfixe d'URL) : fr par défaut, en disponible. */
export default getRequestConfig(async () => {
  const store = await cookies();
  const cookie = store.get(LOCALE_COOKIE)?.value;
  const locale = isLocale(cookie) ? cookie : DEFAULT_LOCALE;
  const base = (await import(`../messages/${locale}.json`)).default;
  const parts = await Promise.all(
    MESSAGE_MODULES.map(async (m) => (await import(`../messages/modules/${m}.${locale}.json`)).default),
  );
  return { locale, messages: Object.assign({}, base, ...parts), timeZone: "UTC" };
});
