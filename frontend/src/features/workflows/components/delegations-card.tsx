"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { UserRoundPlus } from "lucide-react";
import { useTranslations } from "next-intl";
import * as React from "react";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useSession } from "@/features/auth/session";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import type { WorkflowDelegation } from "@/types/domain";
import { workflowsApi } from "../api";

/** Délégation personnelle pendant une absence : je confie MES tâches à un collègue sur une période. Une délégation est
 *  toujours créée par le délégant lui-même ; le backend refuse les chaînes, les chevauchements et les délégués non valides. */
export function DelegationsCard() {
  const t = useTranslations("workflows");
  const tc = useTranslations("common");
  const { company } = useSession();
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const [open, setOpen] = React.useState(false);
  const [email, setEmail] = React.useState("");
  const [from, setFrom] = React.useState("");
  const [to, setTo] = React.useState("");

  const query = useQuery({ queryKey: ["workflow", "delegations", company?.id], queryFn: workflowsApi.delegations });
  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["workflow"] });
  const create = useMutation({
    mutationFn: () => workflowsApi.delegate({ delegate_email: email.trim(), valid_from: from, valid_to: to }),
    onSuccess: () => {
      toast.success(t("delegationCreated"));
      refresh();
      setOpen(false);
      setEmail("");
      setFrom("");
      setTo("");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const revoke = useMutation({
    mutationFn: (d: WorkflowDelegation) => workflowsApi.revokeDelegation(d.id),
    onSuccess: () => { toast.success(t("delegationRevoked")); refresh(); },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const valid = email.includes("@") && from && to && to >= from;

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">{t("delegationsHint")}</p>
        <Dialog open={open} onOpenChange={setOpen}>
          <DialogTrigger asChild>
            <Button variant="outline"><UserRoundPlus aria-hidden /> {t("delegate")}</Button>
          </DialogTrigger>
          <DialogContent closeLabel={tc("close")}>
            <DialogHeader>
              <DialogTitle>{t("delegate")}</DialogTitle>
              <DialogDescription>{t("delegateHint")}</DialogDescription>
            </DialogHeader>
            <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); if (valid) create.mutate(); }}>
              <Field label={t("delegateEmail")} htmlFor="dl-email" required>
                <Input id="dl-email" type="email" autoComplete="off" value={email} onChange={(e) => setEmail(e.target.value)} />
              </Field>
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label={t("validFrom")} htmlFor="dl-from" required>
                  <Input id="dl-from" type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
                </Field>
                <Field label={t("validTo")} htmlFor="dl-to" required>
                  <Input id="dl-to" type="date" min={from || undefined} value={to} onChange={(e) => setTo(e.target.value)} />
                </Field>
              </div>
              <DialogFooter>
                <Button type="button" variant="outline" onClick={() => setOpen(false)}>{tc("cancel")}</Button>
                <Button type="submit" loading={create.isPending} disabled={!valid}>{tc("confirm")}</Button>
              </DialogFooter>
            </form>
          </DialogContent>
        </Dialog>
      </div>
      {query.isLoading ? (
        <Skeleton className="h-20 w-full" />
      ) : query.isError ? (
        <Alert variant="destructive">{errorMessage(query.error)}</Alert>
      ) : !query.data?.results.length ? (
        <Alert variant="info">{t("noDelegations")}</Alert>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("direction")}</TableHead>
              <TableHead>{t("person")}</TableHead>
              <TableHead>{t("period")}</TableHead>
              <TableHead>{tc("status")}</TableHead>
              <TableHead><span className="sr-only">{tc("actions")}</span></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {query.data.results.map((d) => (
              <TableRow key={d.id}>
                <TableCell>{t(`directions.${d.direction}`)}</TableCell>
                <TableCell>{d.direction === "given" ? d.delegate_email : d.delegator_email}</TableCell>
                <TableCell>{d.valid_from} → {d.valid_to}</TableCell>
                <TableCell>
                  {d.revoked_at ? <Badge variant="neutral">{t("revoked")}</Badge> : d.active ? <Badge variant="success">{t("inProgress")}</Badge> : <Badge variant="info">{t("scheduledOrOver")}</Badge>}
                </TableCell>
                <TableCell className="text-right">
                  {d.direction === "given" && !d.revoked_at && (
                    <Button variant="ghost" size="sm" loading={revoke.isPending} onClick={() => revoke.mutate(d)}>{t("revoke")}</Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </div>
  );
}
