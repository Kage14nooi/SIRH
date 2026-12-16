"use client";

import { useTranslations } from "next-intl";
import Link from "next/link";
import { RequirePermission } from "@/components/layout/forbidden";
import { PageHeader } from "@/components/layout/page-header";
import { useSession } from "@/features/auth/session";
import { DelegationsCard } from "@/features/workflows/components/delegations-card";
import { InstancesView } from "@/features/workflows/components/instances-view";
import { TasksList } from "@/features/workflows/components/tasks-list";
import { PERM } from "@/lib/permissions";

export default function WorkflowsPage() {
  const t = useTranslations("workflows");
  const { can } = useSession();
  return (
    <RequirePermission code={PERM.workflowTaskAct}>
      <PageHeader
        title={t("title")}
        description={t("subtitle")}
        actions={can(PERM.workflowDefinitionRead) ? <Link className="text-sm underline underline-offset-4" href="/workflows/definitions">{t("definitions")}</Link> : undefined}
      />
      <div className="space-y-8">
        <section aria-labelledby="wf-tasks">
          <h2 id="wf-tasks" className="mb-3 text-lg font-semibold">{t("myTasks")}</h2>
          <TasksList />
        </section>
        <section aria-labelledby="wf-delegations">
          <h2 id="wf-delegations" className="mb-3 text-lg font-semibold">{t("delegations")}</h2>
          <DelegationsCard />
        </section>
        <section aria-labelledby="wf-instances">
          <h2 id="wf-instances" className="mb-3 text-lg font-semibold">{t("instances")}</h2>
          <InstancesView />
        </section>
      </div>
    </RequirePermission>
  );
}
