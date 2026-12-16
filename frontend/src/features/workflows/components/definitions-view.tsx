"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import * as React from "react";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input, NativeSelect } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useSession } from "@/features/auth/session";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { PERM } from "@/lib/permissions";
import type { ApproverKind, WorkflowDefinition, WorkflowStepDef } from "@/types/domain";
import { workflowsApi, type StepInput } from "../api";
import { codeLabel } from "./tasks-list";

/** Types de demande que des modules enregistrent aujourd'hui (le backend refuse tout autre code). */
const CODES = ["leave.request"];

interface StepForm {
  kind: ApproverKind;
  user: string;
  role: string;
  conditional: boolean;
  days: string;
  remind: string;
  escalate: string;
  escRole: string;
}
const newStep = (): StepForm => ({ kind: "manager", user: "", role: "", conditional: false, days: "", remind: "", escalate: "", escRole: "" });

function describeStep(t: ReturnType<typeof useTranslations<"workflows">>, s: WorkflowStepDef): string {
  const who = s.approver_kind === "manager" ? t("kinds.manager") : s.approver_kind === "role" ? t("kinds.role") : t("kinds.user");
  const c = s.condition;
  const parts = [who];
  if (c) parts.push(t("onlyIf", { field: c.field, op: t(`ops.${c.op}`), value: String(c.value) }));
  if (s.remind_after_hours) parts.push(t("remindAfterShort", { hours: s.remind_after_hours }));
  if (s.escalate_after_hours) parts.push(t("escalateAfterShort", { hours: s.escalate_after_hours }));
  return parts.join(" — ");
}

export function DefinitionsView() {
  const t = useTranslations("workflows");
  const { can, company } = useSession();
  const errorMessage = useApiErrorMessage();
  const query = useQuery({ queryKey: ["workflow", "definitions", company?.id], queryFn: workflowsApi.definitions });
  const manage = can(PERM.workflowDefinitionManage);
  const defs: WorkflowDefinition[] = query.data?.results ?? [];

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">{t("definitionsHint")}</p>
        {manage && <DefinitionDialog />}
      </div>
      {query.isLoading ? (
        <Skeleton className="h-32 w-full" />
      ) : query.isError ? (
        <Alert variant="destructive">{errorMessage(query.error)}</Alert>
      ) : !defs.length ? (
        <Alert variant="warning" title={t("noDefinitionTitle")}>{t("noDefinition")}</Alert>
      ) : (
        defs.map((d) => (
          <Card key={d.id}>
            <CardHeader className="pb-2">
              <CardTitle className="flex flex-wrap items-center gap-2 text-base">
                {codeLabel(t, d.code)} <span className="font-mono text-xs text-muted-foreground">{d.code} v{d.version}</span>
                {d.is_active ? <Badge variant="success">{t("active")}</Badge> : <Badge variant="neutral">{t("archived")}</Badge>}
              </CardTitle>
            </CardHeader>
            <CardContent>
              <ol className="list-decimal space-y-1 pl-5 text-sm">
                {d.steps.map((s) => (
                  <li key={s.position}>{describeStep(t, s)}</li>
                ))}
              </ol>
            </CardContent>
          </Card>
        ))
      )}
    </div>
  );
}

/** Crée la version suivante du circuit : les demandes en cours gardent l'ancienne version (règle du moteur). */
function DefinitionDialog() {
  const t = useTranslations("workflows");
  const tc = useTranslations("common");
  const { company } = useSession();
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const [open, setOpen] = React.useState(false);
  const [code, setCode] = React.useState<string>("leave.request");
  const [label, setLabel] = React.useState("");
  const [steps, setSteps] = React.useState<StepForm[]>([newStep()]);

  const roles = useQuery({ queryKey: ["workflow", "roles", company?.id], queryFn: workflowsApi.roles, enabled: open });
  const members = useQuery({ queryKey: ["workflow", "members", company?.id], queryFn: workflowsApi.members, enabled: open });
  const patch = (i: number, p: Partial<StepForm>) => setSteps((all) => all.map((s, j) => (j === i ? { ...s, ...p } : s)));

  const payload = (): StepInput[] =>
    steps.map((s) => ({
      approver_kind: s.kind,
      ...(s.kind === "user" ? { approver_user: s.user } : {}),
      ...(s.kind === "role" ? { approver_role: Number(s.role) } : {}),
      condition: s.conditional ? { field: "days", op: "gt", value: s.days } : null,
      remind_after_hours: s.remind ? Number(s.remind) : null,
      escalate_after_hours: s.escalate ? Number(s.escalate) : null,
      escalate_role: s.escalate && s.escRole ? Number(s.escRole) : null,
    }));
  const mutation = useMutation({
    mutationFn: () => workflowsApi.createDefinition({ code, label: label.trim(), steps: payload() }),
    onSuccess: () => {
      toast.success(t("definitionCreated"));
      void queryClient.invalidateQueries({ queryKey: ["workflow", "definitions"] });
      setOpen(false);
      setLabel("");
      setSteps([newStep()]);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const valid =
    label.trim() &&
    steps.length > 0 &&
    steps.every((s) => (s.kind !== "user" || s.user) && (s.kind !== "role" || s.role) && (!s.conditional || Number(s.days) > 0) &&
        (!s.remind || Number(s.remind) > 0) && (!s.escalate || Number(s.escalate) > 0) &&
        (!s.remind || !s.escalate || Number(s.remind) < Number(s.escalate)));

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button><Plus aria-hidden /> {t("newDefinition")}</Button>
      </DialogTrigger>
      <DialogContent closeLabel={tc("close")} className="max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{t("newDefinition")}</DialogTitle>
          <DialogDescription>{t("newDefinitionHint")}</DialogDescription>
        </DialogHeader>
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); if (valid) mutation.mutate(); }}>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label={t("kind")} htmlFor="wd-code">
              <NativeSelect id="wd-code" value={code} onChange={(e) => setCode(e.target.value)}>
                {CODES.map((c) => <option key={c} value={c}>{codeLabel(t, c)}</option>)}
              </NativeSelect>
            </Field>
            <Field label={t("label")} htmlFor="wd-label" required>
              <Input id="wd-label" maxLength={150} value={label} onChange={(e) => setLabel(e.target.value)} />
            </Field>
          </div>
          <div className="space-y-3">
            {steps.map((s, i) => (
              <fieldset key={i} className="space-y-3 rounded-md border p-3">
                <legend className="px-1 text-sm font-medium">{t("stepN", { n: i + 1 })}</legend>
                <Field label={t("approver")} htmlFor={`wd-kind-${i}`}>
                  <NativeSelect id={`wd-kind-${i}`} value={s.kind} onChange={(e) => patch(i, { kind: e.target.value as ApproverKind })}>
                    <option value="manager">{t("kinds.manager")}</option>
                    <option value="role">{t("kinds.role")}</option>
                    <option value="user">{t("kinds.user")}</option>
                  </NativeSelect>
                </Field>
                {s.kind === "role" && (
                  <Field label={t("role")} htmlFor={`wd-role-${i}`} required>
                    <NativeSelect id={`wd-role-${i}`} value={s.role} onChange={(e) => patch(i, { role: e.target.value })}>
                      <option value="">—</option>
                      {roles.data?.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
                    </NativeSelect>
                  </Field>
                )}
                {s.kind === "user" && (
                  <Field label={t("user")} htmlFor={`wd-user-${i}`} required>
                    <NativeSelect id={`wd-user-${i}`} value={s.user} onChange={(e) => patch(i, { user: e.target.value })}>
                      <option value="">—</option>
                      {members.data?.results.map((m) => <option key={m.id} value={m.user_public_id}>{m.user_email}</option>)}
                    </NativeSelect>
                  </Field>
                )}
                <label className="flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={s.conditional} onChange={(e) => patch(i, { conditional: e.target.checked })} />
                  {t("onlyIfDays")}
                </label>
                {s.conditional && (
                  <Field label={t("daysThreshold")} htmlFor={`wd-days-${i}`} required>
                    <Input id={`wd-days-${i}`} type="number" min="0" step="0.5" value={s.days} onChange={(e) => patch(i, { days: e.target.value })} />
                  </Field>
                )}
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field label={t("remindAfter")} htmlFor={`wd-remind-${i}`} hint={t("timingHint")}>
                    <Input id={`wd-remind-${i}`} type="number" min="1" step="1" value={s.remind} onChange={(e) => patch(i, { remind: e.target.value })} />
                  </Field>
                  <Field label={t("escalateAfter")} htmlFor={`wd-esc-${i}`} hint={t("escalateHint")}>
                    <Input id={`wd-esc-${i}`} type="number" min="1" step="1" value={s.escalate} onChange={(e) => patch(i, { escalate: e.target.value })} />
                  </Field>
                </div>
                {s.escalate && (
                  <Field label={t("escalateRole")} htmlFor={`wd-escrole-${i}`} hint={t("escalateRoleHint")}>
                    <NativeSelect id={`wd-escrole-${i}`} value={s.escRole} onChange={(e) => patch(i, { escRole: e.target.value })}>
                      <option value="">—</option>
                      {roles.data?.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
                    </NativeSelect>
                  </Field>
                )}
                {steps.length > 1 && (
                  <Button type="button" variant="ghost" size="sm" onClick={() => setSteps((all) => all.filter((_, j) => j !== i))}>
                    <Trash2 aria-hidden /> {t("removeStep")}
                  </Button>
                )}
              </fieldset>
            ))}
            <Button type="button" variant="outline" size="sm" onClick={() => setSteps((all) => [...all, newStep()])}>
              <Plus aria-hidden /> {t("addStep")}
            </Button>
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>{tc("cancel")}</Button>
            <Button type="submit" loading={mutation.isPending} disabled={!valid}>{tc("create")}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
