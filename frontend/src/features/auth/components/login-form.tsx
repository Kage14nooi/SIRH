"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { useForm } from "react-hook-form";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { ApiError } from "@/lib/api/errors";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { applyApiFieldErrors, safeNext, useFieldMessage } from "@/lib/forms";
import { authApi } from "../api";
import { codeSchema, loginSchema, type CodeValues, type LoginValues } from "../schemas";

type Step = "credentials" | "code";

export function LoginForm() {
  const t = useTranslations("auth");
  const router = useRouter();
  const next = safeNext(useSearchParams().get("next"));
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const fm = useFieldMessage();
  const [step, setStep] = React.useState<Step>("credentials");
  const [formError, setFormError] = React.useState<string | null>(null);

  const credentials = useForm<LoginValues>({ resolver: zodResolver(loginSchema), defaultValues: { email: "", password: "" } });
  const second = useForm<CodeValues>({ resolver: zodResolver(codeSchema), defaultValues: { code: "" } });

  function done() {
    queryClient.clear(); // aucune donnée d'une session précédente
    router.replace(next);
    router.refresh();
  }

  const loginMutation = useMutation({
    mutationFn: (v: LoginValues) => authApi.login(v.email, v.password),
    onSuccess: (result) => (result.two_factor_required ? setStep("code") : done()),
    onError: (e) => {
      if (!applyApiFieldErrors(e, credentials.setError)) setFormError(errorMessage(e));
    },
  });

  const codeMutation = useMutation({
    mutationFn: (v: CodeValues) => authApi.verifyTwoFactor(v.code),
    onSuccess: done,
    onError: (e) => {
      // Défi expiré (5 min) : retour à la saisie du mot de passe.
      if (e instanceof ApiError && e.code === "auth.invalid_credentials") {
        setStep("credentials");
        setFormError(t("login.challengeExpired"));
        return;
      }
      if (!applyApiFieldErrors(e, second.setError)) setFormError(errorMessage(e));
    },
  });

  if (step === "code") {
    return (
      <form
        noValidate
        className="space-y-5"
        onSubmit={second.handleSubmit((v) => {
          setFormError(null);
          codeMutation.mutate(v);
        })}
      >
        <div className="space-y-1">
          <h1 className="text-xl font-semibold">{t("twoFactor.title")}</h1>
          <p className="text-sm text-muted-foreground">{t("twoFactor.subtitle")}</p>
        </div>
        {formError && <Alert variant="destructive">{formError}</Alert>}
        <Field label={t("twoFactor.code")} htmlFor="code" error={fm(second.formState.errors.code?.message)} hint={t("twoFactor.hint")}>
          <Input
            id="code"
            autoComplete="one-time-code"
            inputMode="text"
            autoFocus
            aria-invalid={!!second.formState.errors.code}
            aria-describedby="code-msg"
            {...second.register("code")}
          />
        </Field>
        <Button type="submit" className="w-full" loading={codeMutation.isPending}>
          {t("twoFactor.submit")}
        </Button>
        <Button
          type="button"
          variant="ghost"
          className="w-full"
          onClick={() => {
            setStep("credentials");
            setFormError(null);
          }}
        >
          {t("twoFactor.back")}
        </Button>
      </form>
    );
  }

  return (
    <form
      noValidate
      className="space-y-5"
      onSubmit={credentials.handleSubmit((v) => {
        setFormError(null);
        loginMutation.mutate(v);
      })}
    >
      <div className="space-y-1">
        <h1 className="text-xl font-semibold">{t("login.title")}</h1>
        <p className="text-sm text-muted-foreground">{t("login.subtitle")}</p>
      </div>
      {formError && <Alert variant="destructive">{formError}</Alert>}
      <Field label={t("login.email")} htmlFor="email" error={fm(credentials.formState.errors.email?.message)}>
        <Input
          id="email"
          type="email"
          autoComplete="username"
          autoFocus
          aria-invalid={!!credentials.formState.errors.email}
          aria-describedby="email-msg"
          {...credentials.register("email")}
        />
      </Field>
      <Field label={t("login.password")} htmlFor="password" error={fm(credentials.formState.errors.password?.message)}>
        <Input
          id="password"
          type="password"
          autoComplete="current-password"
          aria-invalid={!!credentials.formState.errors.password}
          aria-describedby="password-msg"
          {...credentials.register("password")}
        />
      </Field>
      <Button type="submit" className="w-full" loading={loginMutation.isPending}>
        {t("login.submit")}
      </Button>
      <p className="text-center text-sm">
        <Link href="/forgot-password" className="text-primary underline-offset-4 hover:underline">
          {t("login.forgot")}
        </Link>
      </p>
    </form>
  );
}
