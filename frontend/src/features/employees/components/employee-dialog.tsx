"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { UserPlus } from "lucide-react";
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
import { employeesApi } from "../api";
import { employeeSchema, type EmployeeFormValues, type EmployeeValues } from "../schemas";

export function EmployeeDialog() {
  const t = useTranslations("employees");
  const tc = useTranslations("common");
  const [open, setOpen] = React.useState(false);
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const fm = useFieldMessage();
  const form = useForm<EmployeeFormValues, unknown, EmployeeValues>({
    resolver: zodResolver(employeeSchema),
    defaultValues: { matricule: "", first_name: "", last_name: "", work_email: "" },
  });
  const e = form.formState.errors;

  const mutation = useMutation({
    mutationFn: (v: EmployeeValues) => employeesApi.create({ ...v, work_email: v.work_email || null }),
    onSuccess: () => {
      toast.success(t("created"));
      void queryClient.invalidateQueries({ queryKey: ["employees"] });
      setOpen(false);
      form.reset();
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
          form.reset();
          mutation.reset();
        }
      }}
    >
      <DialogTrigger asChild>
        <Button>
          <UserPlus aria-hidden /> {t("new")}
        </Button>
      </DialogTrigger>
      <DialogContent closeLabel={tc("close")}>
        <DialogHeader>
          <DialogTitle>{t("new")}</DialogTitle>
          <DialogDescription>{t("newDescription")}</DialogDescription>
        </DialogHeader>
        <form noValidate className="space-y-4" onSubmit={form.handleSubmit((v) => mutation.mutate(v))}>
          {topError && <Alert variant="destructive">{topError}</Alert>}
          <Field label={t("matricule")} htmlFor="emp-matricule" required error={fm(e.matricule?.message)}>
            <Input id="emp-matricule" aria-invalid={!!e.matricule} aria-describedby="emp-matricule-msg" {...form.register("matricule")} />
          </Field>
          <Field label={t("firstName")} htmlFor="emp-first" required error={fm(e.first_name?.message)}>
            <Input id="emp-first" aria-invalid={!!e.first_name} aria-describedby="emp-first-msg" {...form.register("first_name")} />
          </Field>
          <Field label={t("lastName")} htmlFor="emp-last" required error={fm(e.last_name?.message)}>
            <Input id="emp-last" aria-invalid={!!e.last_name} aria-describedby="emp-last-msg" {...form.register("last_name")} />
          </Field>
          <Field label={t("workEmail")} htmlFor="emp-email" error={fm(e.work_email?.message)}>
            <Input id="emp-email" type="email" aria-invalid={!!e.work_email} aria-describedby="emp-email-msg" {...form.register("work_email")} />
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
