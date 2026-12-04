"use client";

import { flexRender, getCoreRowModel, useReactTable, type ColumnDef } from "@tanstack/react-table";
import { ArrowDown, ArrowUp, ArrowUpDown, Inbox } from "lucide-react";
import { useTranslations } from "next-intl";
import * as React from "react";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { NativeSelect } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { cn } from "@/lib/utils";
import { nextOrdering, PAGE_SIZES, type TableParams } from "./use-table-params";

interface DataTableProps<T> {
  columns: ColumnDef<T>[];
  data: T[] | undefined;
  total: number;
  params: TableParams;
  onParamsChange: (patch: Partial<TableParams>) => void;
  isLoading: boolean;
  isFetching?: boolean;
  error?: unknown;
  onRetry?: () => void;
  /** Colonnes triables : id de colonne → champ `ordering` du backend. */
  sortFields?: Record<string, string>;
  getRowId?: (row: T) => string;
  emptyMessage?: string;
}

/** Table serveur : pagination, tri et filtres sont délégués à l'API (jamais côté client). */
export function DataTable<T>({
  columns,
  data,
  total,
  params,
  onParamsChange,
  isLoading,
  isFetching,
  error,
  onRetry,
  sortFields = {},
  getRowId,
  emptyMessage,
}: DataTableProps<T>) {
  const t = useTranslations("table");
  const errorMessage = useApiErrorMessage();

  const table = useReactTable({
    data: data ?? [],
    columns,
    getCoreRowModel: getCoreRowModel(),
    manualPagination: true,
    manualSorting: true,
    manualFiltering: true,
    getRowId: getRowId ? (row) => getRowId(row) : undefined,
  });

  const pages = Math.max(1, Math.ceil(total / params.pageSize));
  const from = total === 0 ? 0 : (params.page - 1) * params.pageSize + 1;
  const to = Math.min(total, params.page * params.pageSize);

  if (error) {
    return (
      <Alert variant="destructive" title={t("loadError")}>
        <p>{errorMessage(error)}</p>
        {onRetry && (
          <Button variant="outline" size="sm" className="mt-3" onClick={onRetry}>
            {t("retry")}
          </Button>
        )}
      </Alert>
    );
  }

  return (
    <div className="overflow-hidden rounded-lg border bg-card shadow-card">
      <Table aria-busy={isLoading || isFetching}>
        <TableHeader>
          {table.getHeaderGroups().map((group) => (
            <TableRow key={group.id} className="hover:bg-transparent">
              {group.headers.map((header) => {
                const field = sortFields[header.column.id];
                const active = field && (params.ordering === field || params.ordering === `-${field}`);
                const desc = params.ordering === `-${field}`;
                const label = flexRender(header.column.columnDef.header, header.getContext());
                return (
                  <TableHead
                    key={header.id}
                    aria-sort={active ? (desc ? "descending" : "ascending") : field ? "none" : undefined}
                  >
                    {field ? (
                      <button
                        type="button"
                        className="-ml-1 inline-flex items-center gap-1 rounded px-1 py-0.5 uppercase tracking-wide hover:text-foreground"
                        onClick={() => onParamsChange({ ordering: nextOrdering(params.ordering, field) })}
                      >
                        {label}
                        {active ? (
                          desc ? <ArrowDown className="size-3.5" aria-hidden /> : <ArrowUp className="size-3.5" aria-hidden />
                        ) : (
                          <ArrowUpDown className="size-3.5 opacity-50" aria-hidden />
                        )}
                      </button>
                    ) : (
                      label
                    )}
                  </TableHead>
                );
              })}
            </TableRow>
          ))}
        </TableHeader>
        <TableBody className={cn(isFetching && !isLoading && "opacity-60 transition-opacity")}>
          {isLoading ? (
            Array.from({ length: Math.min(params.pageSize, 6) }).map((_, i) => (
              <TableRow key={i} className="hover:bg-transparent">
                {columns.map((_c, j) => (
                  <TableCell key={j}>
                    <Skeleton className="h-5 w-full max-w-[12rem]" />
                  </TableCell>
                ))}
              </TableRow>
            ))
          ) : table.getRowModel().rows.length === 0 ? (
            <TableRow className="hover:bg-transparent">
              <TableCell colSpan={columns.length} className="py-14 text-center">
                <Inbox className="mx-auto mb-2 size-8 text-muted-foreground" aria-hidden />
                <p className="text-sm text-muted-foreground">{emptyMessage ?? t("empty")}</p>
              </TableCell>
            </TableRow>
          ) : (
            table.getRowModel().rows.map((row) => (
              <TableRow key={row.id}>
                {row.getVisibleCells().map((cell) => (
                  <TableCell key={cell.id}>{flexRender(cell.column.columnDef.cell, cell.getContext())}</TableCell>
                ))}
              </TableRow>
            ))
          )}
        </TableBody>
      </Table>

      <div className="flex flex-col gap-3 border-t px-4 py-3 text-sm sm:flex-row sm:items-center sm:justify-between">
        <p className="text-muted-foreground" aria-live="polite">
          {t("range", { from, to, total })}
        </p>
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 text-muted-foreground">
            {t("rowsPerPage")}
            <NativeSelect
              className="h-8 w-[4.5rem]"
              value={params.pageSize}
              onChange={(e) => onParamsChange({ pageSize: Number(e.target.value) })}
            >
              {PAGE_SIZES.map((size) => (
                <option key={size} value={size}>
                  {size}
                </option>
              ))}
            </NativeSelect>
          </label>
          <span className="text-muted-foreground">{t("page", { page: params.page, pages })}</span>
          <div className="flex gap-1">
            <Button variant="outline" size="sm" disabled={params.page <= 1} onClick={() => onParamsChange({ page: params.page - 1 })}>
              {t("previous")}
            </Button>
            <Button variant="outline" size="sm" disabled={params.page >= pages} onClick={() => onParamsChange({ page: params.page + 1 })}>
              {t("next")}
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
