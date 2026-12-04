"use client";

import { useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { useTranslations } from "next-intl";
import * as React from "react";
import { DataTable } from "@/components/data-table/data-table";
import { SearchInput } from "@/components/data-table/search-input";
import { useTableParams } from "@/components/data-table/use-table-params";
import { Badge } from "@/components/ui/badge";
import { NativeSelect } from "@/components/ui/input";
import { useSession } from "@/features/auth/session";
import { PERM } from "@/lib/permissions";
import type { Establishment } from "@/types/domain";
import { establishmentsApi } from "../api";
import { CreateEstablishmentDialog } from "./establishment-form";

const FILTERS = ["search", "status"] as const;
const SORT_FIELDS = { code: "code", name: "name" };

export function EstablishmentsTable() {
  const t = useTranslations("company.establishments");
  const tc = useTranslations("common");
  const { can, company } = useSession();
  const { params, update } = useTableParams({ filterKeys: FILTERS, defaultOrdering: "code" });

  const query = useQuery({
    queryKey: ["establishments", company?.id, params],
    queryFn: () =>
      establishmentsApi.list({
        page: params.page,
        page_size: params.pageSize,
        ordering: params.ordering,
        search: params.filters.search,
        status: params.filters.status,
      }),
    enabled: can(PERM.establishmentRead),
    placeholderData: (previous) => previous,
  });

  const columns = React.useMemo<ColumnDef<Establishment>[]>(
    () => [
      { id: "code", header: t("code"), cell: ({ row }) => <span className="font-mono text-xs">{row.original.code}</span> },
      { id: "name", header: t("name"), cell: ({ row }) => <span className="font-medium">{row.original.name}</span> },
      { id: "city", header: t("city"), cell: ({ row }) => row.original.city ?? "—" },
      { id: "country", header: t("country"), cell: ({ row }) => row.original.country_code ?? <span className="text-muted-foreground">{t("inherited")}</span> },
      {
        id: "status",
        header: tc("status"),
        cell: ({ row }) => (
          <Badge variant={row.original.status === "active" ? "success" : "neutral"}>{t(`status.${row.original.status}`)}</Badge>
        ),
      },
    ],
    [t, tc],
  );

  return (
    <section aria-labelledby="est-title" className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <h2 id="est-title" className="text-lg font-semibold">
          {t("title")}
        </h2>
        {can(PERM.establishmentCreate) && <CreateEstablishmentDialog />}
      </div>
      <div className="flex flex-col gap-3 sm:flex-row">
        <SearchInput
          value={params.filters.search ?? ""}
          onChange={(search) => update({ filters: { search } })}
          placeholder={t("searchPlaceholder")}
          label={tc("search")}
        />
        <NativeSelect
          aria-label={tc("status")}
          className="sm:w-48"
          value={params.filters.status ?? ""}
          onChange={(e) => update({ filters: { status: e.target.value } })}
        >
          <option value="">{t("allStatuses")}</option>
          <option value="active">{t("status.active")}</option>
          <option value="closed">{t("status.closed")}</option>
        </NativeSelect>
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
    </section>
  );
}
