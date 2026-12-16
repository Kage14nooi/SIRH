"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useTranslations } from "next-intl";
import * as React from "react";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input, NativeSelect } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useSession } from "@/features/auth/session";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { PERM } from "@/lib/permissions";
import type { Contract } from "@/types/domain";
import { contractDetailApi } from "../api";

const UNITS = ["hour", "day", "week", "month", "year"] as const;

/** Rémunération datée : un avenant AJOUTE une ligne (l'ancienne est close la veille). Les montants restent des chaînes décimales
 *  de bout en bout : aucun calcul ni arrondi flottant côté navigateur. Droit sensible, vérifié par le serveur. */
export function SalaryCard({ contract }: { contract: Contract }) {
  const t = useTranslations("contracts.detail");
  const tc = useTranslations("common");
  const { can } = useSession();
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const [open, setOpen] = React.useState(false);
  const [amount, setAmount] = React.useState("");
  const [unit, setUnit] = React.useState<(typeof UNITS)[number]>("month");
  const [from, setFrom] = React.useState("");
  const [reason, setReason] = React.useState("");

  const query = useQuery({ queryKey: ["contract", contract.id, "salaries"], queryFn: () => contractDetailApi.salaries(contract.id) });
  const manage = can(PERM.salaryManage) && contract.status !== "terminated";
  const mutation = useMutation({
    mutationFn: () => contractDetailApi.addSalary(contract.id, { base_amount: amount.trim(), period_unit: unit, valid_from: from, reason: reason.trim() }),
    onSuccess: () => {
      toast.success(t("salarySaved"));
      void queryClient.invalidateQueries({ queryKey: ["contract", contract.id, "salaries"] });
      setOpen(false);
    },
  });
  const valid = /^\d+([.,]\d{1,4})?$/.test(amount.trim().replace(",", ".")) && from;

  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between space-y-0">
        <CardTitle>{t("salary")}</CardTitle>
        {manage && (
          <Button variant="outline" size="sm" onClick={() => { setAmount(""); setFrom(""); setReason(""); mutation.reset(); setOpen(true); }}>
            <Plus aria-hidden /> {contract.status === "draft" ? t("setSalary") : t("amend")}
          </Button>
        )}
      </CardHeader>
      <CardContent>
        {query.isLoading ? (
          <Skeleton className="h-16 w-full" />
        ) : query.isError ? (
          <Alert variant="destructive">{errorMessage(query.error)}</Alert>
        ) : !query.data?.length ? (
          <p className="text-sm text-muted-foreground">{t("noSalary")}</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t("period")}</TableHead>
                <TableHead className="text-right">{t("amount")}</TableHead>
                <TableHead>{t("reason")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {query.data.map((l) => (
                <TableRow key={l.valid_from}>
                  <TableCell>
                    {l.valid_from} → {l.valid_to ?? t("ongoing")}
                  </TableCell>
                  <TableCell className="text-right font-mono">
                    {l.base_amount} {contract.currency_code} / {t(`units.${l.period_unit}`)}
                  </TableCell>
                  <TableCell>{l.change_reason ?? "—"}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent closeLabel={tc("close")}>
          <DialogHeader>
            <DialogTitle>{contract.status === "draft" ? t("setSalary") : t("amend")}</DialogTitle>
            <DialogDescription>{contract.status === "draft" ? t("draftSalaryHint") : t("amendHint")}</DialogDescription>
          </DialogHeader>
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); if (valid) mutation.mutate(); }}>
            {mutation.isError && <Alert variant="destructive">{errorMessage(mutation.error)}</Alert>}
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label={t("amount")} htmlFor="sl-amount" required>
                <Input id="sl-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
              </Field>
              <Field label={t("unit")} htmlFor="sl-unit">
                <NativeSelect id="sl-unit" value={unit} onChange={(e) => setUnit(e.target.value as (typeof UNITS)[number])}>
                  {UNITS.map((u) => (
                    <option key={u} value={u}>
                      {t(`units.${u}`)}
                    </option>
                  ))}
                </NativeSelect>
              </Field>
            </div>
            <Field label={t("effectiveFrom")} htmlFor="sl-from" required>
              <Input id="sl-from" type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
            </Field>
            <Field label={t("reason")} htmlFor="sl-reason">
              <Input id="sl-reason" maxLength={255} value={reason} onChange={(e) => setReason(e.target.value)} />
            </Field>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setOpen(false)}>
                {tc("cancel")}
              </Button>
              <Button type="submit" loading={mutation.isPending} disabled={!valid}>
                {tc("confirm")}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </Card>
  );
}
