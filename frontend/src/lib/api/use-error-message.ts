"use client";

import { useTranslations } from "next-intl";
import * as React from "react";
import { ApiError } from "./errors";

/** Traduit une erreur d'API : code métier connu → texte localisé ; sinon message du serveur.
 *  Le `request_id` est ajouté pour le support. */
export function useApiErrorMessage() {
  const t = useTranslations("errors");
  return React.useCallback(
    (error: unknown): string => {
      if (!(error instanceof ApiError)) return t("generic");
      const key = error.code.replace(/[.]/g, "_");
      // Clés dynamiques : vérifiées à l'exécution (le typage statique ne peut pas les connaître).
      const known = (t as unknown as { has: (k: string) => boolean }).has(key);
      const text = known ? (t as unknown as (k: string) => string)(key) : error.status >= 500 ? t("server") : error.message || t("generic");
      return error.requestId && error.status >= 500 ? `${text} (${error.requestId.slice(0, 8)})` : text;
    },
    [t],
  );
}
