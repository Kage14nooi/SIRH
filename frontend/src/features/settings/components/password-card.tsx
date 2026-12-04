"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { KeyRound } from "lucide-react";
import { useTranslations } from "next-intl";
import * as React from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { authApi } from "@/features/auth/api";
import { passwordChangeSchema, PASSWORD_MIN, type PasswordChangeValues } from "@/features/auth/schemas";
import { ApiError, fieldErrors } from "@/lib/api/errors";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { useFieldMessage } from "@/lib/forms";

const EMPTY: PasswordChangeValues = { current_password: "", new_password: "", confirm: "" };

export function PasswordCard() {
  const t = useTranslations("settings.password");
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const fm = useFieldMessage();
  const form = useForm<PasswordChangeValues>({ resolver: zodResolver(passwordChangeSchema), defaultValues: EMPTY });
  const e = form.formState.errors;

  const mutation = useMutation({
    mutationFn: (v: PasswordChangeValues) => authApi.changePassword(v.current_password, v.new_password),
    onSuccess: (result) => {
      toast.success(t("changed", { count: result.revoked_sessions }));
      form.reset(EMPTY);
      void queryClient.invalidateQueries({ queryKey: ["sessions"] });
    },
    onError: (err) => {
      if (err instanceof ApiError && err.code === "auth.current_password_invalid") {
        form.setError("current_password", { type: "server", message: errorMessage(err) });
        return;
      }
      const fields = fieldErrors(err);  // le backend nomme « password » le champ que l'interface appelle « new_password »
      if (fields) {
        for (const [name, messages] of Object.entries(fields)) {
          form.setError(name === "password" ? "new_password" : (name as keyof PasswordChangeValues), { type: "server", message: messages.join(" ") });
        }
      }
    },
  });
  const topError =
    mutation.isError && !Object.keys(e).length ? errorMessage(mutation.error) : null;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <KeyRound className="size-4" aria-hidden /> {t("title")}
        </CardTitle>
        <CardDescription>{t("description")}</CardDescription>
      </CardHeader>
      <CardContent>
        <form noValidate className="space-y-4" onSubmit={form.handleSubmit((v) => mutation.mutate(v))}>
          {topError && <Alert variant="destructive">{topError}</Alert>}
          <Field label={t("current")} htmlFor="pw-current" error={fm(e.current_password?.message)}>
            <Input id="pw-current" type="password" autoComplete="current-password" aria-invalid={!!e.current_password} aria-describedby="pw-current-msg" {...form.register("current_password")} />
          </Field>
          <Field label={t("new")} htmlFor="pw-new" hint={t("hint", { min: PASSWORD_MIN })} error={fm(e.new_password?.message)}>
            <Input id="pw-new" type="password" autoComplete="new-password" aria-invalid={!!e.new_password} aria-describedby="pw-new-msg" {...form.register("new_password")} />
          </Field>
          <Field label={t("confirm")} htmlFor="pw-confirm" error={fm(e.confirm?.message)}>
            <Input id="pw-confirm" type="password" autoComplete="new-password" aria-invalid={!!e.confirm} aria-describedby="pw-confirm-msg" {...form.register("confirm")} />
          </Field>
          <Button type="submit" loading={mutation.isPending}>
            {t("submit")}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
