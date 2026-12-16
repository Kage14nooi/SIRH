"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import * as React from "react";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { NativeSelect } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useSession } from "@/features/auth/session";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import type { LeaveRequest } from "@/types/domain";
import { leavesApi } from "../api";
import { LEAVE_STATUSES, LeaveStatusBadge } from "./status-badge";

/** Mes demandes. Annuler = en attente, ou approuvée pas encore commencée (le backend tranche, y compris « c'est la mienne »). */
export function MyRequests() {
  const t = useTranslations("leaves");
  const tc = useTranslations("common");
  const { company } = useSession();
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const [status, setStatus] = React.useState("");
  const [target, setTarget] = React.useState<LeaveRequest | null>(null);
  const query = useQuery({ queryKey: ["leaves", "mine", company?.id, status], queryFn: () => leavesApi.mine(status || undefined) });
  const cancel = useMutation({
    mutationFn: (r: LeaveRequest) => leavesApi.cancel(r.id),
    onSuccess: () => {
      toast.success(t("cancelled"));
      void queryClient.invalidateQueries({ queryKey: ["leaves"] });
      void queryClient.invalidateQueries({ queryKey: ["workflow"] });
      setTarget(null);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const today = new Date().toISOString().slice(0, 10);
  const cancellable = (r: LeaveRequest) => r.status === "pending" || (r.status === "approved" && r.start_date > today);

  return (
    <div className="space-y-3">
      <NativeSelect aria-label={tc("status")} className="sm:w-52" value={status} onChange={(e) => setStatus(e.target.value)}>
        <option value="">{t("allStatuses")}</option>
        {LEAVE_STATUSES.map((s) => (
          <option key={s} value={s}>{t(`statuses.${s}`)}</option>
        ))}
      </NativeSelect>
      {query.isLoading ? (
        <Skeleton className="h-32 w-full" />
      ) : query.isError ? (
        <Alert variant="destructive">{errorMessage(query.error)}</Alert>
      ) : !query.data?.results.length ? (
        <Alert variant="info">{t("noRequests")}</Alert>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("type")}</TableHead>
              <TableHead>{t("period")}</TableHead>
              <TableHead>{t("days")}</TableHead>
              <TableHead>{tc("status")}</TableHead>
              <TableHead><span className="sr-only">{tc("actions")}</span></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {query.data.results.map((r) => (
              <TableRow key={r.id}>
                <TableCell className="font-medium">{r.leave_type_code}</TableCell>
                <TableCell>{r.start_date === r.end_date ? r.start_date : `${r.start_date} → ${r.end_date}`}</TableCell>
                <TableCell className="tabular-nums">{Number(r.days)}</TableCell>
                <TableCell><LeaveStatusBadge status={r.status} /></TableCell>
                <TableCell className="text-right">
                  {cancellable(r) && (
                    <Button variant="ghost" size="sm" onClick={() => setTarget(r)}>
                      {t("cancel")}
                    </Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
      <Dialog open={!!target} onOpenChange={(o) => !o && setTarget(null)}>
        <DialogContent closeLabel={tc("close")}>
          <DialogHeader>
            <DialogTitle>{t("cancel")}</DialogTitle>
            <DialogDescription>{target ? `${target.leave_type_code} · ${target.start_date} → ${target.end_date}` : ""}</DialogDescription>
          </DialogHeader>
          <p className="text-sm text-muted-foreground">{t("cancelHint")}</p>
          <DialogFooter>
            <Button variant="outline" onClick={() => setTarget(null)}>{tc("cancel")}</Button>
            <Button variant="destructive" loading={cancel.isPending} onClick={() => target && cancel.mutate(target)}>
              {tc("confirm")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
