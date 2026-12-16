"use client";

import { useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { useTranslations } from "next-intl";
import * as React from "react";
import { DataTable } from "@/components/data-table/data-table";
import { useTableParams } from "@/components/data-table/use-table-params";
import { NativeSelect } from "@/components/ui/input";
import { useSession } from "@/features/auth/session";
import type { LeaveRequest } from "@/types/domain";
import { leavesApi } from "../api";
import { LEAVE_STATUSES, LeaveStatusBadge } from "./status-badge";

const FILTERS = ["status"] as const;

/** Demandes visibles selon le périmètre de l'utilisateur (le backend filtre dans le SQL). Lecture seule : la décision se prend dans « Approbations ». */
export function TeamRequests() {
  const t = useTranslations("leaves");
  const tc = useTranslations("common");
  const { company } = useSession();
  const { params, update } = useTableParams({ filterKeys: FILTERS, defaultOrdering: "-start_date" });
  const query = useQuery({
    queryKey: ["leaves", "team", company?.id, params],
    queryFn: () => leavesApi.list({ page: params.page, page_size: params.pageSize, ordering: params.ordering, status: params.filters.status }),
    placeholderData: (previous) => previous,
  });
  const columns = React.useMemo<ColumnDef<LeaveRequest>[]>(
    () => [
      { id: "employee", header: t("employee"), cell: ({ row }) => <span className="font-mono text-xs">{row.original.employee_matricule}</span> },
      { id: "type", header: t("type"), cell: ({ row }) => row.original.leave_type_code },
      { id: "period", header: t("period"), cell: ({ row }) => (row.original.start_date === row.original.end_date ? row.original.start_date : `${row.original.start_date} → ${row.original.end_date}`) },
      { id: "days", header: t("days"), cell: ({ row }) => Number(row.original.days) },
      { id: "status", header: tc("status"), cell: ({ row }) => <LeaveStatusBadge status={row.original.status} /> },
    ],
    [t, tc],
  );
  return (
    <div className="space-y-4">
      <NativeSelect aria-label={tc("status")} className="sm:w-52" value={params.filters.status ?? ""} onChange={(e) => update({ filters: { status: e.target.value } })}>
        <option value="">{t("allStatuses")}</option>
        {LEAVE_STATUSES.map((s) => (
          <option key={s} value={s}>{t(`statuses.${s}`)}</option>
        ))}
      </NativeSelect>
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
        sortFields={{}}
        getRowId={(row) => row.id}
      />
    </div>
  );
}
