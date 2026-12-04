"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Copy, ShieldCheck } from "lucide-react";
import { useTranslations } from "next-intl";
import { QRCodeSVG } from "qrcode.react";
import * as React from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { authApi } from "@/features/auth/api";
import { codeSchema, disableTwoFactorSchema, type CodeValues, type DisableTwoFactorValues } from "@/features/auth/schemas";
import { useSession } from "@/features/auth/session";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { applyApiFieldErrors, useFieldMessage } from "@/lib/forms";

type Phase = { kind: "idle" } | { kind: "setup"; secret: string; uri: string } | { kind: "codes"; codes: string[] };

export function TwoFactorCard() {
  const t = useTranslations("settings.twoFactor");
  const tc = useTranslations("common");
  const { me } = useSession();
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const fm = useFieldMessage();
  const [phase, setPhase] = React.useState<Phase>({ kind: "idle" });
  const [disabling, setDisabling] = React.useState(false);

  const refreshMe = () => queryClient.invalidateQueries({ queryKey: ["me"] });

  const begin = useMutation({
    mutationFn: authApi.twoFactorSetup,
    onSuccess: (r) => setPhase({ kind: "setup", secret: r.secret, uri: r.otpauth_uri }),
    onError: (e) => toast.error(errorMessage(e)),
  });

  const confirmForm = useForm<CodeValues>({ resolver: zodResolver(codeSchema), defaultValues: { code: "" } });
  const confirm = useMutation({
    mutationFn: (v: CodeValues) => authApi.twoFactorConfirm(v.code),
    onSuccess: (r) => {
      setPhase({ kind: "codes", codes: r.recovery_codes });
      confirmForm.reset();
      void refreshMe();
    },
    onError: (e) => void applyApiFieldErrors(e, confirmForm.setError),
  });

  const disableForm = useForm<DisableTwoFactorValues>({
    resolver: zodResolver(disableTwoFactorSchema),
    defaultValues: { password: "", code: "" },
  });
  const disable = useMutation({
    mutationFn: (v: DisableTwoFactorValues) => authApi.twoFactorDisable(v.password, v.code),
    onSuccess: () => {
      toast.success(t("disabled"));
      setDisabling(false);
      disableForm.reset();
      void refreshMe();
    },
    onError: (e) => void applyApiFieldErrors(e, disableForm.setError),
  });

  if (!me) return null;
  const enabled = me.two_factor_enabled;
  const confirmError = confirm.isError && !confirmForm.formState.errors.code ? errorMessage(confirm.error) : null;
  const disableError = disable.isError && !Object.keys(disableForm.formState.errors).length ? errorMessage(disable.error) : null;

  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      toast.success(tc("copied"));
    } catch {
      toast.error(t("copyFailed"));
    }
  }

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2">
            <ShieldCheck className="size-4" aria-hidden /> {t("title")}
          </CardTitle>
          <Badge variant={enabled ? "success" : "neutral"}>{enabled ? t("on") : t("off")}</Badge>
        </div>
        <CardDescription>{t("description")}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {phase.kind === "codes" && (
          <div className="space-y-3">
            <Alert variant="warning" title={t("recoveryTitle")}>
              {t("recoveryBody")}
            </Alert>
            <ul className="grid grid-cols-2 gap-2 rounded-md border bg-muted p-3 font-mono text-sm">
              {phase.codes.map((c) => (
                <li key={c}>{c}</li>
              ))}
            </ul>
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" onClick={() => void copy(phase.codes.join("\n"))}>
                <Copy aria-hidden /> {tc("copy")}
              </Button>
              <Button onClick={() => setPhase({ kind: "idle" })}>{t("savedCodes")}</Button>
            </div>
          </div>
        )}

        {phase.kind === "setup" && (
          <form noValidate className="space-y-4" onSubmit={confirmForm.handleSubmit((v) => confirm.mutate(v))}>
            <p className="text-sm">{t("scan")}</p>
            <div className="flex flex-col items-start gap-4 sm:flex-row">
              {/* Le rendu du QR a lieu dans le navigateur : le secret ne transite par aucun service tiers. */}
              <div className="rounded-md border bg-white p-3" role="img" aria-label={t("qrLabel")}>
                <QRCodeSVG value={phase.uri} size={160} />
              </div>
              <div className="min-w-0 space-y-1">
                <p className="text-xs text-muted-foreground">{t("manualKey")}</p>
                <code className="block break-all rounded bg-muted px-2 py-1 text-sm">{phase.secret}</code>
              </div>
            </div>
            {confirmError && <Alert variant="destructive">{confirmError}</Alert>}
            <Field label={t("code")} htmlFor="tf-code" error={fm(confirmForm.formState.errors.code?.message)}>
              <Input id="tf-code" inputMode="numeric" autoComplete="one-time-code" aria-describedby="tf-code-msg" aria-invalid={!!confirmForm.formState.errors.code} {...confirmForm.register("code")} />
            </Field>
            <div className="flex gap-2">
              <Button type="submit" loading={confirm.isPending}>
                {t("activate")}
              </Button>
              <Button type="button" variant="ghost" onClick={() => setPhase({ kind: "idle" })}>
                {tc("cancel")}
              </Button>
            </div>
          </form>
        )}

        {phase.kind === "idle" &&
          (enabled ? (
            <Button variant="outline" onClick={() => setDisabling(true)}>
              {t("disable")}
            </Button>
          ) : (
            <Button onClick={() => begin.mutate()} loading={begin.isPending}>
              {t("enable")}
            </Button>
          ))}
      </CardContent>

      <Dialog open={disabling} onOpenChange={setDisabling}>
        <DialogContent closeLabel={tc("close")}>
          <DialogHeader>
            <DialogTitle>{t("disableTitle")}</DialogTitle>
            <DialogDescription>{t("disableBody")}</DialogDescription>
          </DialogHeader>
          <form noValidate className="space-y-4" onSubmit={disableForm.handleSubmit((v) => disable.mutate(v))}>
            {disableError && <Alert variant="destructive">{disableError}</Alert>}
            <Field label={t("password")} htmlFor="dis-pw" error={fm(disableForm.formState.errors.password?.message)}>
              <Input id="dis-pw" type="password" autoComplete="current-password" aria-describedby="dis-pw-msg" {...disableForm.register("password")} />
            </Field>
            <Field label={t("code")} htmlFor="dis-code" error={fm(disableForm.formState.errors.code?.message)}>
              <Input id="dis-code" autoComplete="one-time-code" aria-describedby="dis-code-msg" {...disableForm.register("code")} />
            </Field>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setDisabling(false)}>
                {tc("cancel")}
              </Button>
              <Button type="submit" variant="destructive" loading={disable.isPending}>
                {t("disable")}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </Card>
  );
}
