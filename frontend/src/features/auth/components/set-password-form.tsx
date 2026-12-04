"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import Link from "next/link";
import * as React from "react";
import { useForm } from "react-hook-form";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { applyApiFieldErrors, tokenFromHash, useFieldMessage } from "@/lib/forms";
import { authApi } from "../api";
import { newPasswordSchema, PASSWORD_MIN, type NewPasswordValues } from "../schemas";

/** Formulaire partagé : activation d'un compte invité et réinitialisation de mot de passe.
 *  Le jeton vient du lien reçu par e-mail (#token=…) ; il est à usage unique côté backend. */
export function SetPasswordForm({ mode }: { mode: "activate" | "reset" }) {
  const t = useTranslations("auth");
  const [token, setToken] = React.useState("");
  const [ready, setReady] = React.useState(false);
  React.useEffect(() => {
    // Lecture du fragment puis effacement de l'URL : le jeton ne reste pas dans l'historique.
    const found = tokenFromHash(window.location.hash);
    if (found) setToken(found); // 2e passage (StrictMode) : le fragment est déjà effacé, on garde le jeton
    window.history.replaceState(null, "", window.location.pathname);
    setReady(true);
  }, []);
  const errorMessage = useApiErrorMessage();
  const fm = useFieldMessage();
  const form = useForm<NewPasswordValues>({
    resolver: zodResolver(newPasswordSchema),
    defaultValues: { password: "", confirm: "" },
  });
  const mutation = useMutation({
    mutationFn: (v: NewPasswordValues) =>
      mode === "activate" ? authApi.activate(token, v.password) : authApi.confirmPasswordReset(token, v.password),
    onError: (e) => void applyApiFieldErrors(e, form.setError),
  });

  if (!ready) return null;
  if (!token) return <Alert variant="destructive">{t("setPassword.missingToken")}</Alert>;

  if (mutation.isSuccess) {
    return (
      <div className="space-y-4">
        <Alert variant="success" title={t(`${mode}.doneTitle`)}>
          {t(`${mode}.doneBody`)}
        </Alert>
        <Button asChild className="w-full">
          <Link href="/login">{t("setPassword.toLogin")}</Link>
        </Button>
      </div>
    );
  }

  const topError = mutation.isError && !Object.keys(form.formState.errors).length ? errorMessage(mutation.error) : null;

  return (
    <form noValidate className="space-y-5" onSubmit={form.handleSubmit((v) => mutation.mutate(v))}>
      <div className="space-y-1">
        <h1 className="text-xl font-semibold">{t(`${mode}.title`)}</h1>
        <p className="text-sm text-muted-foreground">{t(`${mode}.subtitle`)}</p>
      </div>
      {topError && <Alert variant="destructive">{topError}</Alert>}
      <Field
        label={t("setPassword.password")}
        htmlFor="password"
        hint={t("setPassword.hint", { min: PASSWORD_MIN })}
        error={fm(form.formState.errors.password?.message)}
      >
        <Input id="password" type="password" autoComplete="new-password" autoFocus aria-invalid={!!form.formState.errors.password} aria-describedby="password-msg" {...form.register("password")} />
      </Field>
      <Field label={t("setPassword.confirm")} htmlFor="confirm" error={fm(form.formState.errors.confirm?.message)}>
        <Input id="confirm" type="password" autoComplete="new-password" aria-invalid={!!form.formState.errors.confirm} aria-describedby="confirm-msg" {...form.register("confirm")} />
      </Field>
      <Button type="submit" className="w-full" loading={mutation.isPending}>
        {t(`${mode}.submit`)}
      </Button>
    </form>
  );
}
