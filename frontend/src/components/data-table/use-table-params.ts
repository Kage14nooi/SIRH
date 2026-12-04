"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import * as React from "react";

export interface TableParams {
  page: number;
  pageSize: number;
  /** Format DRF OrderingFilter : "code" ou "-code". */
  ordering: string;
  filters: Record<string, string>;
}

interface Options {
  filterKeys: readonly string[];
  defaultOrdering?: string;
  defaultPageSize?: number;
}

const PAGE_SIZES = [10, 25, 50, 100] as const;
export { PAGE_SIZES };

/** État de table (page, taille, tri, filtres) conservé dans l'URL : lien partageable,
 *  retour arrière et rechargement conservent la vue. Le serveur fait le tri/filtre/pagination. */
export function useTableParams({ filterKeys, defaultOrdering = "", defaultPageSize = 25 }: Options) {
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams();

  const params = React.useMemo<TableParams>(() => {
    const page = Math.max(1, Number(search.get("page")) || 1);
    const size = Number(search.get("page_size"));
    const filters: Record<string, string> = {};
    for (const key of filterKeys) filters[key] = search.get(key) ?? "";
    return {
      page,
      pageSize: (PAGE_SIZES as readonly number[]).includes(size) ? size : defaultPageSize,
      ordering: search.get("ordering") ?? defaultOrdering,
      filters,
    };
  }, [search, filterKeys, defaultOrdering, defaultPageSize]);

  const update = React.useCallback(
    (patch: Partial<TableParams>) => {
      const next = new URLSearchParams(search.toString());
      const merged = { ...params, ...patch, filters: { ...params.filters, ...patch.filters } };
      // Tout changement de filtre, de tri ou de taille revient à la première page.
      const resetPage = patch.filters || patch.ordering !== undefined || patch.pageSize !== undefined;
      const page = resetPage && patch.page === undefined ? 1 : merged.page;
      const set = (key: string, value: string | number, isDefault: boolean) =>
        value === "" || isDefault ? next.delete(key) : next.set(key, String(value));
      set("page", page, page === 1);
      set("page_size", merged.pageSize, merged.pageSize === defaultPageSize);
      set("ordering", merged.ordering, merged.ordering === defaultOrdering);
      for (const key of filterKeys) set(key, merged.filters[key] ?? "", false);
      const qs = next.toString();
      router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
    },
    [search, params, pathname, router, filterKeys, defaultOrdering, defaultPageSize],
  );

  return { params, update };
}

/** Bascule le tri d'une colonne : aucun → croissant → décroissant → aucun. */
export function nextOrdering(current: string, field: string, fallback = ""): string {
  if (current === field) return `-${field}`;
  if (current === `-${field}`) return fallback;
  return field;
}
