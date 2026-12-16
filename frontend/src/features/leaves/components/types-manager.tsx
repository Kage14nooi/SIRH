"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import * as React from "react";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useSession } from "@/features/auth/session";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { PERM } from "@/lib/permissions";
import type { LeaveType } from "@/types/domain";
import { leavesApi } from "../api";

/** Catalogue des types de congé PROPRE à l'entreprise : aucun droit légal (durée, acquisition, plafond) n'est codé ici. */
export function LeaveTypesManager() {
  const t = useTranslations("leaves");
  const tc = useTranslations("common");
  const { can, company } = useSession();
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const manage = can(PERM.leaveTypeManage);
  const [code, setCode] = React.useState("");
  const [label, setLabel] = React.useState("");
  const [paid, setPaid] = React.useState(true);
  const [counted, setCounted] = React.useState(true);

  const query = useQuery({ queryKey: ["leaves", "types", company?.id], queryFn: leavesApi.types });
  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["leaves"] });
  const create = useMutation({
    mutationFn: () => leavesApi.createType({ code: code.trim(), label: label.trim(), is_paid: paid, requires_balance: counted }),
    onSuccess: () => { toast.success(t("typeCreated")); setCode(""); setLabel(""); setPaid(true); setCounted(true); refresh(); },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const toggle = useMutation({
    mutationFn: (x: LeaveType) => leavesApi.setTypeActive(x.id, !x.is_active),
    onSuccess: refresh,
    onError: (err) => toast.error(errorMessage(err)),
  });

  return (
    <div className="space-y-6">
      <Alert variant="info" title={t("noRuleTitle")}>{t("noRule")}</Alert>
      {manage && (
        <Card>
          <CardHeader><CardTitle>{t("newType")}</CardTitle></CardHeader>
          <CardContent>
            <form className="flex flex-col gap-3 lg:flex-row lg:items-center" onSubmit={(e) => { e.preventDefault(); if (code.trim() && label.trim()) create.mutate(); }}>
              <Input aria-label={t("code")} placeholder={t("code")} className="lg:w-32" maxLength={40} value={code} onChange={(e) => setCode(e.target.value)} />
              <Input aria-label={t("label")} placeholder={t("label")} maxLength={150} value={label} onChange={(e) => setLabel(e.target.value)} />
              <label className="flex items-center gap-2 text-sm whitespace-nowrap"><Checkbox checked={paid} onCheckedChange={(v) => setPaid(v === true)} /> {t("paid")}</label>
              <label className="flex items-center gap-2 text-sm whitespace-nowrap"><Checkbox checked={counted} onCheckedChange={(v) => setCounted(v === true)} /> {t("counted")}</label>
              <Button type="submit" loading={create.isPending} disabled={!code.trim() || !label.trim()}>{tc("create")}</Button>
            </form>
          </CardContent>
        </Card>
      )}
      {query.isLoading ? (
        <Skeleton className="h-32 w-full" />
      ) : query.isError ? (
        <Alert variant="destructive">{errorMessage(query.error)}</Alert>
      ) : (
        query.data?.results.map((x) => (
          <Card key={x.id}>
            <CardHeader className="flex-row items-center justify-between space-y-0">
              <CardTitle className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-base">{x.code}</span> {x.label}
                <Badge variant={x.is_paid ? "success" : "neutral"}>{x.is_paid ? t("paid") : t("unpaid")}</Badge>
                {!x.requires_balance && <Badge variant="info">{t("notCounted")}</Badge>}
                {!x.is_active && <Badge variant="neutral">{t("inactive")}</Badge>}
              </CardTitle>
              {manage && (
                <Button variant="ghost" size="sm" onClick={() => toggle.mutate(x)} disabled={toggle.isPending}>
                  {x.is_active ? t("deactivate") : t("activate")}
                </Button>
              )}
            </CardHeader>
          </Card>
        ))
      )}
    </div>
  );
}
