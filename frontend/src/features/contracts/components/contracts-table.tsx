"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { MoreHorizontal } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import * as React from "react";
import { toast } from "sonner";
import { DataTable } from "@/components/data-table/data-table";
import { useTableParams } from "@/components/data-table/use-table-params";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Field } from "@/components/ui/field";
import { Input, NativeSelect } from "@/components/ui/input";
import { useSession } from "@/features/auth/session";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { PERM } from "@/lib/permissions";
import type { Contract, ContractStatus } from "@/types/domain";
import { contractsApi } from "../api";
import { ContractDialog } from "./contract-dialog";

const FILTERS = ["status"] as const;
const SORT_FIELDS = { start_date: "start_date", end_date: "end_date", status: "status" };
const STATUSES: ContractStatus[] = ["draft", "active", "suspended", "terminated"];
const VARIANT: Record<ContractStatus, NonNullable<BadgeProps["variant"]>> = {
  draft: "neutral",
  in_validation: "info",
  active: "success",
  suspended: "warning",
  terminated: "neutral",
};

type Action = "activate" | "suspend" | "resume" | "terminate";

export function ContractsTable() {
  const t = useTranslations("contracts");
  const tc = useTranslations("common");
  const { can, company } = useSession();
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const { params, update } = useTableParams({ filterKeys: FILTERS, defaultOrdering: "-start_date" });
  const [pending, setPending] = React.useState<{ contract: Contract; action: Action } | null>(null);
  const [date, setDate] = React.useState("");
  const [reason, setReason] = React.useState("");
  const manage = can(PERM.contractManage);
  const approve = can(PERM.contractApprove);

  const query = useQuery({
    queryKey: ["contracts", company?.id, params],
    queryFn: () => contractsApi.list({ page: params.page, page_size: params.pageSize, ordering: params.ordering, status: params.filters.status }),
    placeholderData: (previous) => previous,
  });

  const mutation = useMutation({
    mutationFn: ({ contract, action }: { contract: Contract; action: Action }) => {
      if (action === "terminate") return contractsApi.terminate(contract.id, date, reason);
      return contractsApi[action](contract.id);
    },
    onSuccess: () => {
      toast.success(t("updated"));
      void queryClient.invalidateQueries({ queryKey: ["contracts"] });
      setPending(null);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  /** Confort d'affichage uniquement : le backend refuse toute transition ou approbation non autorisée. */
  const actionsFor = (c: Contract): Action[] => {
    const list: Action[] = [];
    if (c.status === "draft" && approve) list.push("activate");
    if (manage && c.status === "active") list.push("suspend", "terminate");
    if (manage && c.status === "suspended") list.push("resume", "terminate");
    return list;
  };

  const columns = React.useMemo<ColumnDef<Contract>[]>(
    () => [
      { id: "employee", header: t("employee"), cell: ({ row }) => <Link className="font-medium underline-offset-4 hover:underline" href={`/contracts/${row.original.id}`}>{row.original.employee.name} <span className="font-mono text-xs text-muted-foreground">{row.original.employee.matricule}</span></Link> },
      { id: "type", header: t("type"), cell: ({ row }) => row.original.contract_type.label },
      { id: "start_date", header: t("startDate"), cell: ({ row }) => row.original.start_date },
      { id: "end_date", header: t("endDate"), cell: ({ row }) => row.original.end_date ?? t("openEnded") },
      { id: "rate", header: t("rate"), cell: ({ row }) => `${Math.round(Number(row.original.working_time_rate) * 100)} %` },
      { id: "status", header: tc("status"), cell: ({ row }) => <Badge variant={VARIANT[row.original.status]}>{t(`statuses.${row.original.status}`)}</Badge> },
      {
        id: "actions",
        header: () => <span className="sr-only">{tc("actions")}</span>,
        cell: ({ row }) => {
          const actions = actionsFor(row.original);
          if (actions.length === 0) return null;
          return (
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="ghost" size="icon" aria-label={tc("actions")}>
                  <MoreHorizontal aria-hidden />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                {actions.map((action) => (
                  <DropdownMenuItem
                    key={action}
                    onSelect={() => {
                      setDate("");
                      setReason("");
                      setPending({ contract: row.original, action });
                    }}
                  >
                    {t(`actions.${action}`)}
                  </DropdownMenuItem>
                ))}
              </DropdownMenuContent>
            </DropdownMenu>
          );
        },
      },
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [t, tc, manage, approve],
  );

  const terminating = pending?.action === "terminate";
  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <NativeSelect aria-label={tc("status")} className="sm:w-52" value={params.filters.status ?? ""} onChange={(e) => update({ filters: { status: e.target.value } })}>
          <option value="">{t("allStatuses")}</option>
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {t(`statuses.${s}`)}
            </option>
          ))}
        </NativeSelect>
        {manage && <ContractDialog />}
      </div>
      <DataTable
        columns={columns}
        data={query.data?.results}
        total={query.data?.count ?? 0}
        params={params}
        onParamsChange={update}
        isLoading={query.isLoading}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        sortFields={SORT_FIELDS}
        getRowId={(row) => row.id}
      />
      <Dialog open={!!pending} onOpenChange={(o) => !o && setPending(null)}>
        <DialogContent closeLabel={tc("close")}>
          <DialogHeader>
            <DialogTitle>{pending ? t(`actions.${pending.action}`) : ""}</DialogTitle>
            <DialogDescription>{pending ? `${pending.contract.employee.name} · ${pending.contract.contract_type.label}` : ""}</DialogDescription>
          </DialogHeader>
          {pending?.action === "activate" && <p className="text-sm text-muted-foreground">{t("approveHint")}</p>}
          {terminating && (
            <div className="space-y-4">
              <Field label={t("terminationDate")} htmlFor="ct-term" required>
                <Input id="ct-term" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
              </Field>
              <Field label={t("terminationReason")} htmlFor="ct-reason" required>
                <Input id="ct-reason" maxLength={255} value={reason} onChange={(e) => setReason(e.target.value)} />
              </Field>
            </div>
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setPending(null)}>
              {tc("cancel")}
            </Button>
            <Button loading={mutation.isPending} disabled={terminating && (!date || !reason.trim())} onClick={() => pending && mutation.mutate(pending)}>
              {tc("confirm")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
