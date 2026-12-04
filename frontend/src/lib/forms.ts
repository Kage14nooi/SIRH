"use client";

import { useTranslations } from "next-intl";
import * as React from "react";
import type { FieldPath, FieldValues, UseFormSetError } from "react-hook-form";
import { fieldErrors } from "@/lib/api/errors";

/** Reporte les erreurs de validation du backend (400 validation.error) sur les champs du formulaire.
 *  Retourne true si l'erreur a été entièrement gérée. Le backend reste l'autorité de validation. */
export function applyApiFieldErrors<T extends FieldValues>(error: unknown, setError: UseFormSetError<T>): boolean {
  const errors = fieldErrors(error);
  if (!errors) return false;
  let any = false;
  for (const [name, messages] of Object.entries(errors)) {
    setError(name as FieldPath<T>, { type: "server", message: messages.join(" ") });
    any = true;
  }
  return any;
}

/** Les schémas Zod portent des CLÉS de message (`required`, `emailInvalid`…), traduites ici.
 *  Un message qui n'est pas une clé connue (erreur serveur) est affiché tel quel. */
export function useFieldMessage() {
  const t = useTranslations("validation");
  return React.useCallback(
    (message: string | undefined): string | undefined => {
      if (!message) return undefined;
      const has = (t as unknown as { has: (k: string) => boolean }).has(message);
      return has ? (t as unknown as (k: string) => string)(message) : message;
    },
    [t],
  );
}

/** Redirection post-connexion : uniquement un chemin interne (anti open-redirect). */
export function safeNext(next: string | null | undefined, fallback = "/dashboard"): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.includes("\\")) return fallback;
  return next;
}

/** Extrait le jeton d'un fragment `#token=…` (lien e-mail). Le fragment n'est jamais envoyé au serveur :
 *  le jeton reste hors des journaux Nginx et de l'en-tête Referer. Format strict : base64url uniquement. */
export function tokenFromHash(hash: string): string {
  const match = /^#?token=([A-Za-z0-9_-]{16,200})$/.exec(hash);
  return match?.[1] ?? "";
}
