"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { MoreHorizontal } from "lucide-react";
import { useTranslations } from "next-intl";
import * as React from "react";
import { toast } from "sonner";
import { DataTable } from "@/components/data-table/data-table";
import { useTableParams } from "@/components/data-table/use-table-params";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { NativeSelect } from "@/components/ui/input";
import { useSession } from "@/features/auth/session";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { PERM } from "@/lib/permissions";
import type { Membership, MembershipStatus } from "@/types/domain";
import { membershipsApi } from "../api";
import { InviteDialog } from "./invite-dialog";

const FILTERS = ["status"] as const;
const SORT_FIELDS = { status: "status" };
const VARIANT: Record<MembershipStatus, NonNullable<BadgeProps["variant"]>> = {
  active: "success",
  invited: "info",
  suspended: "warning",
  revoked: "neutral",
};

type PendingAction = { membership: Membership; status: "suspended" | "active" | "revoked" };

export function MembersTable() {
  const t = useTranslations("users");
  const tc = useTranslations("common");
  const { can, company, me } = useSession();
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const { params, update } = useTableParams({ filterKeys: FILTERS, defaultOrdering: "id" });
  const [pending, setPending] = React.useState<PendingAction | null>(null);
  const manage = can(PERM.membershipsManage);

  const query = useQuery({
    queryKey: ["memberships", company?.id, params],
    queryFn: () =>
      membershipsApi.list({ page: params.page, page_size: params.pageSize, ordering: params.ordering, status: params.filters.status }),
    placeholderData: (previous) => previous,
  });

  const mutation = useMutation({
    mutationFn: (a: PendingAction) => membershipsApi.update(a.membership.id, { status: a.status }),
    onSuccess: () => {
      toast.success(t("updated"));
      void queryClient.invalidateQueries({ queryKey: ["memberships"] });
      setPending(null);
    },
    onError: (err) => {
      toast.error(errorMessage(err));
      setPending(null);
    },
  });

  const columns = React.useMemo<ColumnDef<Membership>[]>(() => {
    const base: ColumnDef<Membership>[] = [
      { id: "email", header: t("email"), cell: ({ row }) => <span className="font-medium">{row.original.user_email}</span> },
      { id: "role", header: t("role"), cell: ({ row }) => row.original.role_name },
      { id: "scope", header: t("scope"), cell: ({ row }) => t(`scopes.${row.original.scope_type as "company" | "establishment" | "department" | "subordinates" | "self"}`) },
      { id: "status", header: tc("status"), cell: ({ row }) => <Badge variant={VARIANT[row.original.status]}>{t(`statuses.${row.original.status}`)}</Badge> },
    ];
    if (!manage) return base;
    base.push({
      id: "actions",
      header: () => <span className="sr-only">{tc("actions")}</span>,
      cell: ({ row }) => {
        const m = row.original;
        const isSelf = m.user_email === me?.email; // confort : le backend refuse de toute façon
        const actions: { status: PendingAction["status"]; label: string }[] =
          m.status === "active"
            ? [{ status: "suspended", label: t("actions.suspend") }, { status: "revoked", label: t("actions.revoke") }]
            : m.status === "suspended"
              ? [{ status: "active", label: t("actions.reactivate") }, { status: "revoked", label: t("actions.revoke") }]
              : m.status === "invited"
                ? [{ status: "revoked", label: t("actions.revoke") }]
                : [];
        if (isSelf || actions.length === 0) return null;
        return (
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="ghost" size="icon" aria-label={tc("actions")}>
                <MoreHorizontal aria-hidden />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              {actions.map((a) => (
                <DropdownMenuItem key={a.status} onSelect={() => setPending({ membership: m, status: a.status })}>
                  {a.label}
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
        );
      },
    });
    return base;
  }, [t, tc, manage, me?.email]);

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <NativeSelect
          aria-label={tc("status")}
          className="sm:w-52"
          value={params.filters.status ?? ""}
          onChange={(e) => update({ filters: { status: e.target.value } })}
        >
          <option value="">{t("allStatuses")}</option>
          {(["active", "invited", "suspended", "revoked"] as const).map((s) => (
            <option key={s} value={s}>
              {t(`statuses.${s}`)}
            </option>
          ))}
        </NativeSelect>
        {manage && <InviteDialog />}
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
        getRowId={(row) => String(row.id)}
      />
      <Dialog open={!!pending} onOpenChange={(o) => !o && setPending(null)}>
        <DialogContent closeLabel={tc("close")}>
          <DialogHeader>
            <DialogTitle>{pending ? t(`confirm.${pending.status}.title`) : ""}</DialogTitle>
            <DialogDescription>{pending ? t(`confirm.${pending.status}.body`, { email: pending.membership.user_email }) : ""}</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setPending(null)}>
              {tc("cancel")}
            </Button>
            <Button
              variant={pending?.status === "revoked" ? "destructive" : "default"}
              loading={mutation.isPending}
              onClick={() => pending && mutation.mutate(pending)}
            >
              {tc("confirm")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
