"use client";

import { ShieldAlert } from "lucide-react";
import { useTranslations } from "next-intl";
import { useSession } from "@/features/auth/session";

/** Garde de PAGE (confort) : le backend renvoie de toute façon 403 pour les données. */
export function RequirePermission({ code, children }: { code: string; children: React.ReactNode }) {
  const t = useTranslations("shell");
  const { can, status } = useSession();
  if (status !== "authenticated") return null;
  if (!can(code)) {
    return (
      <div className="flex flex-col items-center gap-3 py-24 text-center">
        <ShieldAlert className="size-10 text-muted-foreground" aria-hidden />
        <h1 className="text-xl font-semibold">{t("forbiddenTitle")}</h1>
        <p className="max-w-md text-sm text-muted-foreground">{t("forbiddenBody")}</p>
      </div>
    );
  }
  return <>{children}</>;
}
