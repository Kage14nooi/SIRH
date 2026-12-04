"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useTranslations } from "next-intl";
import * as React from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { applyApiFieldErrors, useFieldMessage } from "@/lib/forms";
import { establishmentsApi } from "../api";
import { establishmentSchema, toEstablishmentInput, type EstablishmentFormValues } from "../schemas";

const EMPTY: EstablishmentFormValues = { code: "", name: "", city: "", address: "", country_code: "", timezone: "" };

export function CreateEstablishmentDialog() {
  const t = useTranslations("company.establishments");
  const tc = useTranslations("common");
  const [open, setOpen] = React.useState(false);
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const fm = useFieldMessage();
  const form = useForm<EstablishmentFormValues>({ resolver: zodResolver(establishmentSchema), defaultValues: EMPTY });
  const e = form.formState.errors;

  const mutation = useMutation({
    mutationFn: (v: EstablishmentFormValues) => establishmentsApi.create(toEstablishmentInput(v)),
    onSuccess: () => {
      toast.success(t("created"));
      void queryClient.invalidateQueries({ queryKey: ["establishments"] });
      setOpen(false);
      form.reset(EMPTY);
    },
    onError: (err) => void applyApiFieldErrors(err, form.setError),
  });

  const topError = mutation.isError && !Object.keys(e).length ? errorMessage(mutation.error) : null;

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) {
          form.reset(EMPTY);
          mutation.reset();
        }
      }}
    >
      <DialogTrigger asChild>
        <Button>
          <Plus aria-hidden /> {t("new")}
        </Button>
      </DialogTrigger>
      <DialogContent closeLabel={tc("close")}>
        <DialogHeader>
          <DialogTitle>{t("new")}</DialogTitle>
          <DialogDescription>{t("newDescription")}</DialogDescription>
        </DialogHeader>
        <form noValidate className="space-y-4" onSubmit={form.handleSubmit((v) => mutation.mutate(v))}>
          {topError && <Alert variant="destructive">{topError}</Alert>}
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label={t("code")} htmlFor="est-code" required error={fm(e.code?.message)}>
              <Input id="est-code" aria-invalid={!!e.code} aria-describedby="est-code-msg" {...form.register("code")} />
            </Field>
            <Field label={t("name")} htmlFor="est-name" required error={fm(e.name?.message)}>
              <Input id="est-name" aria-invalid={!!e.name} aria-describedby="est-name-msg" {...form.register("name")} />
            </Field>
            <Field label={t("city")} htmlFor="est-city" error={fm(e.city?.message)}>
              <Input id="est-city" aria-describedby="est-city-msg" {...form.register("city")} />
            </Field>
            <Field label={t("country")} htmlFor="est-country" hint={t("inheritHint")} error={fm(e.country_code?.message)}>
              <Input id="est-country" maxLength={2} placeholder="MG" aria-invalid={!!e.country_code} aria-describedby="est-country-msg" {...form.register("country_code")} />
            </Field>
          </div>
          <Field label={t("address")} htmlFor="est-address" error={fm(e.address?.message)}>
            <Input id="est-address" aria-describedby="est-address-msg" {...form.register("address")} />
          </Field>
          <Field label={t("timezone")} htmlFor="est-tz" hint={t("inheritHint")} error={fm(e.timezone?.message)}>
            <Input id="est-tz" placeholder="Indian/Antananarivo" aria-describedby="est-tz-msg" {...form.register("timezone")} />
          </Field>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>
              {tc("cancel")}
            </Button>
            <Button type="submit" loading={mutation.isPending}>
              {tc("create")}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
