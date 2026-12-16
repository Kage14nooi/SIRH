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
import type { Employee, EmployeeStatus } from "@/types/domain";
import { employeesApi } from "../api";
import { EmployeeDialog } from "./employee-dialog";

const FILTERS = ["status", "search"] as const;
const SORT_FIELDS = { matricule: "matricule", name: "last_name", status: "status", hire_date: "hire_date" };
const STATUSES: EmployeeStatus[] = ["candidate", "hired", "active", "suspended", "exited"];
const VARIANT: Record<EmployeeStatus, NonNullable<BadgeProps["variant"]>> = {
  candidate: "neutral",
  hired: "info",
  active: "success",
  suspended: "warning",
  exited: "neutral",
};

type Action = "hire" | "activate" | "suspend" | "exit";
type Pending = { employee: Employee; action: Action };

/** Actions de cycle de vie proposées selon le statut : confort d'affichage, le backend valide chaque transition. */
function actionsFor(status: EmployeeStatus): Action[] {
  return {
    candidate: ["hire"],
    hired: ["activate", "exit"],
    active: ["suspend", "exit"],
    suspended: ["activate", "exit"],
    exited: [],
  }[status] as Action[];
}

export function EmployeesTable() {
  const t = useTranslations("employees");
  const tc = useTranslations("common");
  const { can, company } = useSession();
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const { params, update } = useTableParams({ filterKeys: FILTERS, defaultOrdering: "last_name" });
  const [pending, setPending] = React.useState<Pending | null>(null);
  const [date, setDate] = React.useState("");
  const [reason, setReason] = React.useState("");
  const manage = can(PERM.employeeManage);

  const query = useQuery({
    queryKey: ["employees", company?.id, params],
    queryFn: () =>
      employeesApi.list({
        page: params.page,
        page_size: params.pageSize,
        ordering: params.ordering,
        status: params.filters.status,
        search: params.filters.search,
      }),
    placeholderData: (previous) => previous,
  });

  const needsDate = pending?.action === "hire" || pending?.action === "exit";
  const mutation = useMutation({
    mutationFn: (p: Pending) => {
      const id = p.employee.id;
      if (p.action === "hire") return employeesApi.hire(id, date);
      if (p.action === "exit") return employeesApi.exit(id, date, reason);
      return p.action === "activate" ? employeesApi.activate(id) : employeesApi.suspend(id);
    },
    onSuccess: () => {
      toast.success(t("updated"));
      void queryClient.invalidateQueries({ queryKey: ["employees"] });
      setPending(null);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const columns = React.useMemo<ColumnDef<Employee>[]>(() => {
    const base: ColumnDef<Employee>[] = [
      { id: "matricule", header: t("matricule"), cell: ({ row }) => <span className="font-mono text-sm">{row.original.matricule}</span> },
      { id: "name", header: t("name"), cell: ({ row }) => <Link className="font-medium underline-offset-4 hover:underline" href={`/employees/${row.original.id}`}>{row.original.first_name} {row.original.last_name}</Link> },
      { id: "department", header: t("department"), cell: ({ row }) => row.original.assignment?.department.name ?? "—" },
      { id: "position", header: t("position"), cell: ({ row }) => row.original.assignment?.position.title ?? "—" },
      { id: "hire_date", header: t("hireDate"), cell: ({ row }) => row.original.hire_date ?? "—" },
      { id: "status", header: tc("status"), cell: ({ row }) => <Badge variant={VARIANT[row.original.status]}>{t(`statuses.${row.original.status}`)}</Badge> },
    ];
    if (!manage) return base;
    base.push({
      id: "actions",
      header: () => <span className="sr-only">{tc("actions")}</span>,
      cell: ({ row }) => {
        const actions = actionsFor(row.original.status);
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
                    setPending({ employee: row.original, action });
                  }}
                >
                  {t(`actions.${action}`)}
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
        );
      },
    });
    return base;
  }, [t, tc, manage]);

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-col gap-3 sm:flex-row">
          <Input
            aria-label={tc("search")}
            placeholder={t("searchPlaceholder")}
            className="sm:w-64"
            defaultValue={params.filters.search ?? ""}
            onKeyDown={(e) => e.key === "Enter" && update({ filters: { search: e.currentTarget.value } })}
            onBlur={(e) => e.currentTarget.value !== (params.filters.search ?? "") && update({ filters: { search: e.currentTarget.value } })}
          />
          <NativeSelect aria-label={tc("status")} className="sm:w-52" value={params.filters.status ?? ""} onChange={(e) => update({ filters: { status: e.target.value } })}>
            <option value="">{t("allStatuses")}</option>
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {t(`statuses.${s}`)}
              </option>
            ))}
          </NativeSelect>
        </div>
        {manage && <EmployeeDialog />}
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
            <DialogDescription>
              {pending ? `${pending.employee.first_name} ${pending.employee.last_name} (${pending.employee.matricule})` : ""}
            </DialogDescription>
          </DialogHeader>
          {needsDate && (
            <div className="space-y-4">
              <Field label={pending?.action === "hire" ? t("hireDate") : t("exitDate")} htmlFor="emp-date" required>
                <Input id="emp-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
              </Field>
              {pending?.action === "exit" && (
                <Field label={t("exitReason")} htmlFor="emp-reason">
                  <Input id="emp-reason" value={reason} maxLength={255} onChange={(e) => setReason(e.target.value)} />
                </Field>
              )}
            </div>
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setPending(null)}>
              {tc("cancel")}
            </Button>
            <Button loading={mutation.isPending} disabled={needsDate && !date} onClick={() => pending && mutation.mutate(pending)}>
              {tc("confirm")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
