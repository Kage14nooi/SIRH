"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FilePlus } from "lucide-react";
import { useTranslations } from "next-intl";
import * as React from "react";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input, NativeSelect } from "@/components/ui/input";
import { useSession } from "@/features/auth/session";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { PERM } from "@/lib/permissions";
import { contractsApi } from "../api";

/** Création d'un brouillon (et de sa rémunération initiale si le droit existe). L'activation reste une approbation distincte. */
export function ContractDialog() {
  const t = useTranslations("contracts");
  const tc = useTranslations("common");
  const { can, company } = useSession();
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const [open, setOpen] = React.useState(false);
  const [f, setF] = React.useState({ employee: "", establishment: "", type: "", start: "", end: "", amount: "" });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF((s) => ({ ...s, [k]: e.target.value }));
  const canSalary = can(PERM.salaryManage);

  const employees = useQuery({ queryKey: ["contract-form", "employees", company?.id], queryFn: contractsApi.employees, enabled: open });
  const types = useQuery({ queryKey: ["contract-form", "types", company?.id], queryFn: contractsApi.types, enabled: open && can(PERM.contractTypeRead) });
  const establishments = useQuery({ queryKey: ["contract-form", "establishments", company?.id], queryFn: contractsApi.establishments, enabled: open });
  const chosenType = types.data?.results.find((x) => x.id === f.type);

  const mutation = useMutation({
    mutationFn: async () => {
      const contract = await contractsApi.create({
        employee: f.employee,
        establishment: f.establishment,
        contract_type: f.type,
        start_date: f.start,
        end_date: chosenType?.is_fixed_term ? f.end || null : null,
      });
      if (canSalary && f.amount) await contractsApi.setSalary(contract.id, { base_amount: f.amount, period_unit: "month", valid_from: f.start });
      return contract;
    },
    onSuccess: () => {
      toast.success(t("created"));
      void queryClient.invalidateQueries({ queryKey: ["contracts"] });
      setOpen(false);
      setF({ employee: "", establishment: "", type: "", start: "", end: "", amount: "" });
    },
  });
  const valid = f.employee && f.establishment && f.type && f.start && (!chosenType?.is_fixed_term || f.end);

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) mutation.reset();
      }}
    >
      <DialogTrigger asChild>
        <Button>
          <FilePlus aria-hidden /> {t("new")}
        </Button>
      </DialogTrigger>
      <DialogContent closeLabel={tc("close")}>
        <DialogHeader>
          <DialogTitle>{t("new")}</DialogTitle>
          <DialogDescription>{t("newDescription")}</DialogDescription>
        </DialogHeader>
        <form
          noValidate
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (valid) mutation.mutate();
          }}
        >
          {mutation.isError && <Alert variant="destructive">{errorMessage(mutation.error)}</Alert>}
          <Field label={t("employee")} htmlFor="ct-emp" required>
            <NativeSelect id="ct-emp" value={f.employee} onChange={set("employee")}>
              <option value="">{t("choose")}</option>
              {employees.data?.results.filter((x) => x.status !== "exited").map((x) => (
                <option key={x.id} value={x.id}>
                  {x.matricule} · {x.first_name} {x.last_name}
                </option>
              ))}
            </NativeSelect>
          </Field>
          <Field label={t("establishment")} htmlFor="ct-est" required>
            <NativeSelect id="ct-est" value={f.establishment} onChange={set("establishment")}>
              <option value="">{t("choose")}</option>
              {establishments.data?.results.map((x) => (
                <option key={x.id} value={x.id}>
                  {x.code} · {x.name}
                </option>
              ))}
            </NativeSelect>
          </Field>
          <Field label={t("type")} htmlFor="ct-type" required hint={types.data?.results.length === 0 ? t("noTypes") : undefined}>
            <NativeSelect id="ct-type" value={f.type} onChange={set("type")}>
              <option value="">{t("choose")}</option>
              {types.data?.results.filter((x) => x.is_active).map((x) => (
                <option key={x.id} value={x.id}>
                  {x.code} · {x.label}
                </option>
              ))}
            </NativeSelect>
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label={t("startDate")} htmlFor="ct-start" required>
              <Input id="ct-start" type="date" value={f.start} onChange={set("start")} />
            </Field>
            {chosenType?.is_fixed_term && (
              <Field label={t("endDate")} htmlFor="ct-end" required>
                <Input id="ct-end" type="date" value={f.end} onChange={set("end")} />
              </Field>
            )}
          </div>
          {canSalary && (
            <Field label={t("monthlySalary")} htmlFor="ct-amount" hint={t("salaryHint")}>
              <Input id="ct-amount" inputMode="decimal" pattern="[0-9]*[.]?[0-9]*" value={f.amount} onChange={set("amount")} />
            </Field>
          )}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>
              {tc("cancel")}
            </Button>
            <Button type="submit" loading={mutation.isPending} disabled={!valid}>
              {tc("create")}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
