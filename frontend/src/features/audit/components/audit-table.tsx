"use client";

import { useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { useFormatter, useTranslations } from "next-intl";
import * as React from "react";
import { DataTable } from "@/components/data-table/data-table";
import { SearchInput } from "@/components/data-table/search-input";
import { useTableParams } from "@/components/data-table/use-table-params";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { useSession } from "@/features/auth/session";
import type { AuditEntry } from "@/types/domain";
import { auditApi } from "../api";

const FILTERS = ["action", "date_from", "date_to"] as const;

/** `datetime-local` (heure du navigateur) → ISO UTC attendu par l'API. */
function toIso(local: string): string | undefined {
  if (!local) return undefined;
  const d = new Date(local);
  return Number.isNaN(d.getTime()) ? undefined : d.toISOString();
}

export function AuditTable() {
  const t = useTranslations("audit");
  const tc = useTranslations("common");
  const format = useFormatter();
  const { company } = useSession();
  const { params, update } = useTableParams({ filterKeys: FILTERS });
  const [detail, setDetail] = React.useState<AuditEntry | null>(null);

  const query = useQuery({
    queryKey: ["audit", company?.id, params],
    queryFn: () =>
      auditApi.list({
        page: params.page,
        page_size: params.pageSize,
        action: params.filters.action || undefined,
        date_from: toIso(params.filters.date_from ?? ""),
        date_to: toIso(params.filters.date_to ?? ""),
      }),
    placeholderData: (previous) => previous,
  });

  const columns = React.useMemo<ColumnDef<AuditEntry>[]>(
    () => [
      {
        id: "date",
        header: t("date"),
        cell: ({ row }) => (
          <time dateTime={row.original.occurred_at} className="whitespace-nowrap">
            {format.dateTime(new Date(row.original.occurred_at), { dateStyle: "medium", timeStyle: "medium" })}
          </time>
        ),
      },
      { id: "action", header: t("action"), cell: ({ row }) => <span className="font-mono text-xs">{row.original.action}</span> },
      {
        id: "object",
        header: t("object"),
        cell: ({ row }) => (
          <span>
            {row.original.object_type}
            {row.original.object_id !== null && <span className="text-muted-foreground"> #{row.original.object_id}</span>}
          </span>
        ),
      },
      { id: "actor", header: t("actor"), cell: ({ row }) => (row.original.user_id !== null ? `#${row.original.user_id}` : <span className="text-muted-foreground">{t("system")}</span>) },
      { id: "ip", header: t("ip"), cell: ({ row }) => row.original.ip_address ?? "—" },
      {
        id: "details",
        header: () => <span className="sr-only">{t("details")}</span>,
        cell: ({ row }) => (
          <Button variant="ghost" size="sm" onClick={() => setDetail(row.original)}>
            {t("details")}
          </Button>
        ),
      },
    ],
    [t, format],
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
        <SearchInput
          value={params.filters.action ?? ""}
          onChange={(action) => update({ filters: { action } })}
          placeholder={t("actionPlaceholder")}
          label={t("action")}
        />
        <label className="flex flex-col gap-1 text-xs text-muted-foreground">
          {t("from")}
          <Input type="datetime-local" className="sm:w-52" value={params.filters.date_from ?? ""} onChange={(e) => update({ filters: { date_from: e.target.value } })} />
        </label>
        <label className="flex flex-col gap-1 text-xs text-muted-foreground">
          {t("to")}
          <Input type="datetime-local" className="sm:w-52" value={params.filters.date_to ?? ""} onChange={(e) => update({ filters: { date_to: e.target.value } })} />
        </label>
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
        getRowId={(row) => String(row.id)}
      />
      <Dialog open={!!detail} onOpenChange={(o) => !o && setDetail(null)}>
        <DialogContent closeLabel={tc("close")} className="max-w-xl">
          <DialogHeader>
            <DialogTitle className="font-mono text-base">{detail?.action}</DialogTitle>
            <DialogDescription>{detail?.request_id ? `${t("requestId")} : ${detail.request_id}` : null}</DialogDescription>
          </DialogHeader>
          <pre className="max-h-80 overflow-auto rounded-md bg-muted p-3 text-xs">
            {detail?.changes ? JSON.stringify(detail.changes, null, 2) : t("noChanges")}
          </pre>
        </DialogContent>
      </Dialog>
    </div>
  );
}
