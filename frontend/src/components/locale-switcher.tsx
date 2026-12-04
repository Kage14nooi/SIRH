"use client";

import { useLocale, useTranslations } from "next-intl";
import { useRouter } from "next/navigation";
import { NativeSelect } from "@/components/ui/input";
import { isLocale, LOCALE_COOKIE, LOCALES } from "@/i18n/config";

/** `labelled` : un <label> visible est déjà associé au champ (htmlFor) ; ne pas le masquer par un aria-label. */
export function LocaleSwitcher({ id = "locale", labelled = false }: { id?: string; labelled?: boolean }) {
  const t = useTranslations("common");
  const locale = useLocale();
  const router = useRouter();

  function change(value: string) {
    if (!isLocale(value)) return;
    document.cookie = `${LOCALE_COOKIE}=${value}; path=/; max-age=31536000; SameSite=Lax`;
    router.refresh();
  }

  return (
    <NativeSelect id={id} aria-label={labelled ? undefined : t("language")} value={locale} onChange={(e) => change(e.target.value)} className="w-auto">
      {LOCALES.map((l) => (
        <option key={l} value={l}>
          {l === "fr" ? "Français" : "English"}
        </option>
      ))}
    </NativeSelect>
  );
}
