"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import * as React from "react";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input, NativeSelect } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useSession } from "@/features/auth/session";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { PERM } from "@/lib/permissions";
import type { ContractTypeRule, ContractTypeWithRules, RuleKind, RuleStatus } from "@/types/domain";
import { contractTypesApi } from "../api";

const KINDS: RuleKind[] = ["max_duration_months", "max_renewals", "trial_max_days", "notice_days"];
const STATUSES: RuleStatus[] = ["draft", "sourced", "validated"];
const VARIANT: Record<RuleStatus, NonNullable<BadgeProps["variant"]>> = { draft: "neutral", sourced: "info", validated: "success" };

export function TypesManager() {
  const t = useTranslations("contractTypes");
  const tc = useTranslations("common");
  const { can, company } = useSession();
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const manage = can(PERM.contractTypeManage);
  const [code, setCode] = React.useState("");
  const [label, setLabel] = React.useState("");
  const [fixed, setFixed] = React.useState(false);

  const query = useQuery({ queryKey: ["contract-types", company?.id], queryFn: contractTypesApi.list });
  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["contract-types"] });
  const create = useMutation({
    mutationFn: () => contractTypesApi.create({ code: code.trim(), label: label.trim(), is_fixed_term: fixed }),
    onSuccess: () => { toast.success(t("created")); setCode(""); setLabel(""); setFixed(false); refresh(); },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const toggle = useMutation({
    mutationFn: (x: ContractTypeWithRules) => contractTypesApi.setActive(x.id, !x.is_active),
    onSuccess: refresh,
    onError: (err) => toast.error(errorMessage(err)),
  });

  return (
    <div className="space-y-6">
      <Alert variant="info" title={t("noticeTitle")}>
        {t("notice")}
      </Alert>
      {manage && (
        <Card>
          <CardHeader>
            <CardTitle>{t("new")}</CardTitle>
          </CardHeader>
          <CardContent>
            <form className="flex flex-col gap-2 sm:flex-row sm:items-center" onSubmit={(e) => { e.preventDefault(); if (code.trim() && label.trim()) create.mutate(); }}>
              <Input aria-label={t("code")} placeholder={t("code")} className="sm:w-32" maxLength={40} value={code} onChange={(e) => setCode(e.target.value)} />
              <Input aria-label={t("label")} placeholder={t("label")} maxLength={150} value={label} onChange={(e) => setLabel(e.target.value)} />
              <label className="flex items-center gap-2 text-sm whitespace-nowrap">
                <Checkbox checked={fixed} onCheckedChange={(v) => setFixed(v === true)} /> {t("fixedTerm")}
              </label>
              <Button type="submit" loading={create.isPending} disabled={!code.trim() || !label.trim()}>
                {tc("create")}
              </Button>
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
              <CardTitle className="flex items-center gap-2">
                <span className="font-mono text-base">{x.code}</span> {x.label}
                {x.is_fixed_term && <Badge variant="info">{t("fixedTerm")}</Badge>}
                {!x.is_active && <Badge variant="neutral">{t("inactive")}</Badge>}
              </CardTitle>
              {manage && (
                <Button variant="ghost" size="sm" onClick={() => toggle.mutate(x)} disabled={toggle.isPending}>
                  {x.is_active ? t("deactivate") : t("activate")}
                </Button>
              )}
            </CardHeader>
            <CardContent>
              <RulesEditor type={x} manage={manage} onChanged={refresh} />
            </CardContent>
          </Card>
        ))
      )}
    </div>
  );
}

function RulesEditor({ type, manage, onChanged }: { type: ContractTypeWithRules; manage: boolean; onChanged: () => void }) {
  const t = useTranslations("contractTypes");
  const errorMessage = useApiErrorMessage();
  const [kind, setKind] = React.useState<RuleKind>("max_duration_months");
  const [value, setValue] = React.useState("");
  const [status, setStatus] = React.useState<RuleStatus>("draft");
  const [url, setUrl] = React.useState("");
  const [note, setNote] = React.useState("");

  const save = useMutation({
    mutationFn: () => contractTypesApi.setRule(type.id, { kind, value: Number(value), status, source_url: url.trim(), note: note.trim() } as ContractTypeRule),
    onSuccess: () => { toast.success(t("ruleSaved")); setValue(""); setUrl(""); setNote(""); onChanged(); },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const remove = useMutation({
    mutationFn: (k: string) => contractTypesApi.removeRule(type.id, k),
    onSuccess: onChanged,
    onError: (err) => toast.error(errorMessage(err)),
  });
  const needsSource = status !== "draft" && !url.trim();

  return (
    <div className="space-y-3">
      {type.rules.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t("noRules")}</p>
      ) : (
        <ul className="space-y-1 text-sm">
          {type.rules.map((r) => (
            <li key={r.kind} className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{t(`kinds.${r.kind}`)}</span> = {r.value}
              <Badge variant={VARIANT[r.status]}>{t(`statuses.${r.status}`)}</Badge>
              {r.status === "draft" ? <span className="text-muted-foreground">{t("notApplied")}</span> : (
                <a className="underline underline-offset-4" href={r.source_url} target="_blank" rel="noopener noreferrer">
                  {t("source")}
                </a>
              )}
              {r.kind === "notice_days" && <span className="text-muted-foreground">{t("informational")}</span>}
              {manage && (
                <Button variant="ghost" size="icon" aria-label={t("remove")} onClick={() => remove.mutate(r.kind)}>
                  <Trash2 aria-hidden />
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
      {manage && (
        <form className="grid gap-2 sm:grid-cols-6" onSubmit={(e) => { e.preventDefault(); if (value !== "" && !needsSource) save.mutate(); }}>
          <NativeSelect aria-label={t("kind")} className="sm:col-span-2" value={kind} onChange={(e) => setKind(e.target.value as RuleKind)}>
            {KINDS.map((k) => <option key={k} value={k}>{t(`kinds.${k}`)}</option>)}
          </NativeSelect>
          <Input aria-label={t("value")} placeholder={t("value")} inputMode="numeric" value={value} onChange={(e) => setValue(e.target.value.replace(/\D/g, ""))} />
          <NativeSelect aria-label={t("status")} className="sm:col-span-1" value={status} onChange={(e) => setStatus(e.target.value as RuleStatus)}>
            {STATUSES.map((s) => <option key={s} value={s}>{t(`statuses.${s}`)}</option>)}
          </NativeSelect>
          <Input aria-label={t("sourceUrl")} placeholder={t("sourceUrl")} className="sm:col-span-2" value={url} onChange={(e) => setUrl(e.target.value)} />
          <Input aria-label={t("note")} placeholder={t("note")} className="sm:col-span-5" maxLength={255} value={note} onChange={(e) => setNote(e.target.value)} />
          <Button type="submit" loading={save.isPending} disabled={value === "" || needsSource}>
            {t("saveRule")}
          </Button>
          {needsSource && <p className="text-xs text-destructive sm:col-span-6">{t("sourceRequired")}</p>}
        </form>
      )}
    </div>
  );
}
