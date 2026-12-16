"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import * as React from "react";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input, NativeSelect } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useSession } from "@/features/auth/session";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { PERM } from "@/lib/permissions";
import type { LeaveBalance } from "@/types/domain";
import { leavesApi } from "../api";

/** Soldes des employés visibles. Le crédit est SAISI par les RH (aucune règle d'acquisition légale n'est codée) ; motif obligatoire. */
export function BalancesAdmin() {
  const t = useTranslations("leaves");
  const tc = useTranslations("common");
  const { can, company } = useSession();
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const manage = can(PERM.leaveBalanceManage);
  const [target, setTarget] = React.useState<LeaveBalance | null>(null);
  const [days, setDays] = React.useState("");
  const [reason, setReason] = React.useState("");
  const [kind, setKind] = React.useState<"credit" | "adjustment">("credit");

  const balances = useQuery({ queryKey: ["leaves", "balances", company?.id], queryFn: leavesApi.balances });
  const employees = useQuery({ queryKey: ["leaves", "employees", company?.id], queryFn: leavesApi.employees, enabled: can(PERM.employeeRead) });
  const names = new Map(employees.data?.results.map((e) => [e.id, `${e.last_name} ${e.first_name}`.trim()]));

  const mutation = useMutation({
    mutationFn: () => leavesApi.adjust({ employee: target!.employee, leave_type: target!.leave_type, days, reason: reason.trim(), kind }),
    onSuccess: () => {
      toast.success(t("balanceUpdated"));
      void queryClient.invalidateQueries({ queryKey: ["leaves"] });
      close();
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const close = () => { setTarget(null); setDays(""); setReason(""); setKind("credit"); };
  const n = Number(days);
  const valid = days !== "" && n !== 0 && (n * 2) % 1 === 0 && (kind === "adjustment" || n > 0) && reason.trim().length > 0;

  if (balances.isLoading) return <Skeleton className="h-32 w-full" />;
  if (balances.isError) return <Alert variant="destructive">{errorMessage(balances.error)}</Alert>;
  if (!balances.data?.length) return <Alert variant="info">{t("noBalances")}</Alert>;
  return (
    <>
      <Alert variant="info" title={t("noRuleTitle")}>{t("noRule")}</Alert>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{t("employee")}</TableHead>
            <TableHead>{t("type")}</TableHead>
            <TableHead className="text-right">{t("balance")}</TableHead>
            <TableHead className="text-right">{t("pending")}</TableHead>
            <TableHead className="text-right">{t("availableDays")}</TableHead>
            <TableHead><span className="sr-only">{tc("actions")}</span></TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {balances.data.map((b) => (
            <TableRow key={`${b.employee}-${b.leave_type}`}>
              <TableCell className="font-medium">{names.get(b.employee) ?? b.employee.slice(0, 8)}</TableCell>
              <TableCell>{b.leave_type_code}</TableCell>
              <TableCell className="text-right tabular-nums">{Number(b.balance)}</TableCell>
              <TableCell className="text-right tabular-nums">{Number(b.pending)}</TableCell>
              <TableCell className="text-right tabular-nums">{Number(b.available)}</TableCell>
              <TableCell className="text-right">
                {manage && <Button variant="ghost" size="sm" onClick={() => setTarget(b)}>{t("adjust")}</Button>}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <Dialog open={!!target} onOpenChange={(o) => !o && close()}>
        <DialogContent closeLabel={tc("close")}>
          <DialogHeader>
            <DialogTitle>{t("adjust")}</DialogTitle>
            <DialogDescription>{target ? `${names.get(target.employee) ?? ""} · ${target.leave_type_code}` : ""}</DialogDescription>
          </DialogHeader>
          <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); if (valid) mutation.mutate(); }}>
            <Field label={t("kind")} htmlFor="adj-kind">
              <NativeSelect id="adj-kind" value={kind} onChange={(e) => setKind(e.target.value as "credit" | "adjustment")}>
                <option value="credit">{t("kinds.credit")}</option>
                <option value="adjustment">{t("kinds.adjustment")}</option>
              </NativeSelect>
            </Field>
            <Field label={t("days")} htmlFor="adj-days" hint={kind === "credit" ? t("creditHint") : t("adjustHint")} required>
              <Input id="adj-days" type="number" step="0.5" value={days} onChange={(e) => setDays(e.target.value)} />
            </Field>
            <Field label={t("reason")} htmlFor="adj-reason" required>
              <Input id="adj-reason" maxLength={255} value={reason} onChange={(e) => setReason(e.target.value)} />
            </Field>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={close}>{tc("cancel")}</Button>
              <Button type="submit" loading={mutation.isPending} disabled={!valid}>{tc("confirm")}</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}
