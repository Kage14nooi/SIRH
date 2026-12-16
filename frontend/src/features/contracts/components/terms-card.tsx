"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarPlus, Ban } from "lucide-react";
import { useTranslations } from "next-intl";
import * as React from "react";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { useSession } from "@/features/auth/session";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { PERM } from "@/lib/permissions";
import type { Contract } from "@/types/domain";
import { contractDetailApi } from "../api";

type Mode = "extend" | "cancel" | null;

export function TermsCard({ contract }: { contract: Contract }) {
  const t = useTranslations("contracts.detail");
  const tk = useTranslations("contracts");
  const tc = useTranslations("common");
  const { can } = useSession();
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const [mode, setMode] = React.useState<Mode>(null);
  const [date, setDate] = React.useState("");
  const [reason, setReason] = React.useState("");
  const manage = can(PERM.contractManage);
  const canExtend = manage && contract.contract_type.is_fixed_term && (contract.status === "active" || contract.status === "suspended");
  const canCancel = manage && contract.status === "draft";

  const amendments = useQuery({ queryKey: ["contract", contract.id, "amendments"], queryFn: () => contractDetailApi.amendments(contract.id) });
  const mutation = useMutation({
    mutationFn: () => (mode === "extend" ? contractDetailApi.extend(contract.id, date, reason.trim()) : contractDetailApi.cancel(contract.id, reason.trim())),
    onSuccess: () => {
      toast.success(tk("updated"));
      void queryClient.invalidateQueries({ queryKey: ["contract", contract.id] });
      void queryClient.invalidateQueries({ queryKey: ["contracts"] });
      setMode(null);
    },
  });
  const open = (m: Mode) => { setDate(""); setReason(""); mutation.reset(); setMode(m); };

  const rows: [string, React.ReactNode][] = [
    [tk("employee"), `${contract.employee.name} (${contract.employee.matricule})`],
    [tk("type"), contract.contract_type.label],
    [tk("establishment"), contract.establishment.name],
    [t("position"), contract.position?.title ?? "—"],
    [tk("startDate"), contract.start_date],
    [tk("endDate"), contract.end_date ?? tk("openEnded")],
    [t("trialEnd"), contract.trial_end_date ?? "—"],
    [tk("rate"), `${Math.round(Number(contract.working_time_rate) * 100)} %`],
    [t("currency"), contract.currency_code],
    [tc("status"), <Badge key="s">{tk(`statuses.${contract.status}`)}</Badge>],
  ];
  if (contract.termination_reason) rows.push([t("terminationReason"), contract.termination_reason]);

  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between space-y-0">
        <CardTitle>{t("terms")}</CardTitle>
        <div className="flex gap-2">
          {canExtend && (
            <Button variant="outline" size="sm" onClick={() => open("extend")}>
              <CalendarPlus aria-hidden /> {t("extend")}
            </Button>
          )}
          {canCancel && (
            <Button variant="outline" size="sm" onClick={() => open("cancel")}>
              <Ban aria-hidden /> {t("cancel")}
            </Button>
          )}
        </div>
      </CardHeader>
      <CardContent className="space-y-6">
        <dl className="grid gap-x-8 gap-y-3 sm:grid-cols-2">
          {rows.map(([label, value]) => (
            <div key={label}>
              <dt className="text-sm text-muted-foreground">{label}</dt>
              <dd className="font-medium">{value}</dd>
            </div>
          ))}
        </dl>
        {!!amendments.data?.length && (
          <div>
            <h3 className="mb-2 text-sm font-semibold">{t("amendments")}</h3>
            <ul className="space-y-1 text-sm">
              {amendments.data.map((a) => (
                <li key={a.created_at}>
                  {a.previous_end_date} → <strong>{a.new_end_date}</strong> · {a.reason}
                </li>
              ))}
            </ul>
          </div>
        )}
      </CardContent>
      <Dialog open={mode !== null} onOpenChange={(o) => !o && setMode(null)}>
        <DialogContent closeLabel={tc("close")}>
          <DialogHeader>
            <DialogTitle>{mode === "extend" ? t("extend") : t("cancel")}</DialogTitle>
          </DialogHeader>
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); mutation.mutate(); }}>
            {mutation.isError && <Alert variant="destructive">{errorMessage(mutation.error)}</Alert>}
            {mode === "extend" && (
              <Field label={t("newEndDate")} htmlFor="tm-date" required>
                <Input id="tm-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
              </Field>
            )}
            <Field label={t("reason")} htmlFor="tm-reason" required>
              <Input id="tm-reason" maxLength={255} value={reason} onChange={(e) => setReason(e.target.value)} />
            </Field>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setMode(null)}>
                {tc("cancel")}
              </Button>
              <Button type="submit" loading={mutation.isPending} disabled={!reason.trim() || (mode === "extend" && !date)}>
                {tc("confirm")}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </Card>
  );
}
