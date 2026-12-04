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
import { useFieldMessage } from "@/lib/forms";
import { authApi } from "../api";
import { forgotSchema, type ForgotValues } from "../schemas";

export function ForgotForm() {
  const t = useTranslations("auth");
  const errorMessage = useApiErrorMessage();
  const fm = useFieldMessage();
  const form = useForm<ForgotValues>({ resolver: zodResolver(forgotSchema), defaultValues: { email: "" } });
  const mutation = useMutation({ mutationFn: (v: ForgotValues) => authApi.requestPasswordReset(v.email) });

  if (mutation.isSuccess) {
    // Réponse volontairement identique que le compte existe ou non (pas d'énumération).
    return (
      <div className="space-y-4">
        <Alert variant="success" title={t("forgot.sentTitle")}>
          {t("forgot.sentBody")}
        </Alert>
        <Link href="/login" className="block text-center text-sm text-primary hover:underline">
          {t("forgot.back")}
        </Link>
      </div>
    );
  }

  return (
    <form noValidate className="space-y-5" onSubmit={form.handleSubmit((v) => mutation.mutate(v))}>
      <div className="space-y-1">
        <h1 className="text-xl font-semibold">{t("forgot.title")}</h1>
        <p className="text-sm text-muted-foreground">{t("forgot.subtitle")}</p>
      </div>
      {mutation.isError && <Alert variant="destructive">{errorMessage(mutation.error)}</Alert>}
      <Field label={t("login.email")} htmlFor="email" error={fm(form.formState.errors.email?.message)}>
        <Input id="email" type="email" autoComplete="email" autoFocus aria-invalid={!!form.formState.errors.email} aria-describedby="email-msg" {...form.register("email")} />
      </Field>
      <Button type="submit" className="w-full" loading={mutation.isPending}>
        {t("forgot.submit")}
      </Button>
      <Link href="/login" className="block text-center text-sm text-primary hover:underline">
        {t("forgot.back")}
      </Link>
    </form>
  );
}
