"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import * as React from "react";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input, NativeSelect } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useSession } from "@/features/auth/session";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import type { WorkflowTask, WorkflowTaskStatus } from "@/types/domain";
import { workflowsApi } from "../api";

const VARIANT: Record<WorkflowTaskStatus, NonNullable<BadgeProps["variant"]>> = {
  pending: "info", approved: "success", rejected: "destructive", cancelled: "neutral",
};
/** Types de demande connus de l'interface ; un code inconnu s'affiche tel quel. */
export function codeLabel(t: ReturnType<typeof useTranslations<"workflows">>, code: string): string {
  return code === "leave.request" ? t("codes.leave_request") : code;
}

type TaskView = "pending" | "approved" | "rejected";
const VIEWS: TaskView[] = ["pending", "approved", "rejected"];

/** Résumé fourni par le module métier (ex. congé : employé, type, dates, jours). */
export function TaskSummary({ task }: { task: WorkflowTask }) {
  const t = useTranslations("workflows");
  const s = task.summary;
  if (!s) return <span className="text-muted-foreground">#{task.instance.target_id}</span>;
  const period = s.start_date && s.end_date ? (s.start_date === s.end_date ? s.start_date : `${s.start_date} → ${s.end_date}`) : null;
  return (
    <div className="space-y-0.5">
      {s.employee && <p className="font-medium">{s.employee}</p>}
      <p className="text-xs text-muted-foreground">
        {[s.leave_type, period, s.days ? t("daysCount", { days: Number(s.days) }) : null].filter(Boolean).join(" · ")}
      </p>
    </div>
  );
}

/** Mes tâches d'approbation. L'autorisation de décider vient de l'affectation de la tâche, vérifiée par le backend (sinon 404). */
export function TasksList() {
  const t = useTranslations("workflows");
  const tc = useTranslations("common");
  const { company } = useSession();
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const [view, setView] = React.useState<TaskView>("pending");
  const [pending, setPending] = React.useState<{ task: WorkflowTask; approve: boolean } | null>(null);
  const [comment, setComment] = React.useState("");

  const query = useQuery({ queryKey: ["workflow", "tasks", company?.id, view], queryFn: () => workflowsApi.tasks(view), refetchInterval: view === "pending" ? 60_000 : false });
  const decide = useMutation({
    mutationFn: ({ task, approve }: { task: WorkflowTask; approve: boolean }) =>
      approve ? workflowsApi.approve(task.id, comment.trim()) : workflowsApi.reject(task.id, comment.trim()),
    onSuccess: (_d, v) => {
      toast.success(v.approve ? t("approved") : t("rejected"));
      void queryClient.invalidateQueries({ queryKey: ["workflow"] });
      void queryClient.invalidateQueries({ queryKey: ["leaves"] });
      void queryClient.invalidateQueries({ queryKey: ["notifications"] });
      setPending(null);
      setComment("");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  return (
    <div className="space-y-3">
      <NativeSelect aria-label={tc("status")} className="sm:w-52" value={view} onChange={(e) => setView(e.target.value as TaskView)}>
        {VIEWS.map((s) => (
          <option key={s} value={s}>{t(`taskViews.${s}`)}</option>
        ))}
      </NativeSelect>
      {query.isLoading ? (
        <Skeleton className="h-32 w-full" />
      ) : query.isError ? (
        <Alert variant="destructive">{errorMessage(query.error)}</Alert>
      ) : !query.data?.results.length ? (
        <Alert variant="info">{t(view === "pending" ? "noTasks" : "noHistory")}</Alert>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("request")}</TableHead>
              <TableHead>{t("kind")}</TableHead>
              <TableHead>{t("step")}</TableHead>
              <TableHead>{tc("status")}</TableHead>
              <TableHead><span className="sr-only">{tc("actions")}</span></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {query.data.results.map((task) => (
              <TableRow key={task.id}>
                <TableCell><TaskSummary task={task} /></TableCell>
                <TableCell>{codeLabel(t, task.instance.code)}</TableCell>
                <TableCell>
                  {task.step}
                  <span className="ml-2 inline-flex gap-1 align-middle">
                    {task.escalated && <Badge variant="warning">{t("escalated")}</Badge>}
                    {task.delegated_from && <Badge variant="info">{t("delegatedToMe")}</Badge>}
                    {task.on_behalf_of && <Badge variant="neutral">{t("decidedOnBehalf")}</Badge>}
                  </span>
                </TableCell>
                <TableCell><Badge variant={VARIANT[task.status]}>{t(`taskStatuses.${task.status}`)}</Badge></TableCell>
                <TableCell className="space-x-1 text-right whitespace-nowrap">
                  {task.status === "pending" && (
                    <>
                      <Button size="sm" onClick={() => { setComment(""); setPending({ task, approve: true }); }}>{t("approve")}</Button>
                      <Button size="sm" variant="outline" onClick={() => { setComment(""); setPending({ task, approve: false }); }}>{t("reject")}</Button>
                    </>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
      <Dialog open={!!pending} onOpenChange={(o) => !o && setPending(null)}>
        <DialogContent closeLabel={tc("close")}>
          <DialogHeader>
            <DialogTitle>{pending?.approve ? t("approve") : t("reject")}</DialogTitle>
            <DialogDescription>{pending?.task.summary?.employee ?? pending?.task.step ?? ""}</DialogDescription>
          </DialogHeader>
          <Field label={t("comment")} htmlFor="wf-comment" hint={t("commentHint")}>
            <Input id="wf-comment" maxLength={500} value={comment} onChange={(e) => setComment(e.target.value)} />
          </Field>
          <DialogFooter>
            <Button variant="outline" onClick={() => setPending(null)}>{tc("cancel")}</Button>
            <Button variant={pending?.approve ? "default" : "destructive"} loading={decide.isPending} onClick={() => pending && decide.mutate(pending)}>
              {tc("confirm")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
