"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { Alert } from "@/components/ui/alert";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useSession } from "@/features/auth/session";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import type { WorkflowInstanceStatus } from "@/types/domain";
import { workflowsApi } from "../api";
import { codeLabel } from "./tasks-list";

const VARIANT: Record<WorkflowInstanceStatus, NonNullable<BadgeProps["variant"]>> = {
  in_progress: "info", approved: "success", rejected: "destructive", cancelled: "neutral",
};

/** Suivi des demandes : toutes celles de l'entreprise avec `workflows.instance.read`, sinon seulement les miennes. */
export function InstancesView() {
  const t = useTranslations("workflows");
  const tc = useTranslations("common");
  const { company } = useSession();
  const errorMessage = useApiErrorMessage();
  const query = useQuery({ queryKey: ["workflow", "instances", company?.id], queryFn: workflowsApi.instances });
  if (query.isLoading) return <Skeleton className="h-32 w-full" />;
  if (query.isError) return <Alert variant="destructive">{errorMessage(query.error)}</Alert>;
  if (!query.data?.results.length) return <Alert variant="info">{t("noInstances")}</Alert>;
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>{t("kind")}</TableHead>
          <TableHead>{t("startedOn")}</TableHead>
          <TableHead>{t("currentStep")}</TableHead>
          <TableHead>{tc("status")}</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {query.data.results.map((i) => (
          <TableRow key={i.id}>
            <TableCell className="font-medium">{codeLabel(t, i.code)} <span className="font-mono text-xs text-muted-foreground">v{i.version}</span></TableCell>
            <TableCell>{i.created_at.slice(0, 10)}</TableCell>
            <TableCell>{i.current_position ?? "—"}</TableCell>
            <TableCell><Badge variant={VARIANT[i.status]}>{t(`instanceStatuses.${i.status}`)}</Badge></TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
