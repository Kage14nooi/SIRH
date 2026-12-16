"use client";

import { useTranslations } from "next-intl";
import { RequirePermission } from "@/components/layout/forbidden";
import { PageHeader } from "@/components/layout/page-header";
import { DefinitionsView } from "@/features/workflows/components/definitions-view";
import { PERM } from "@/lib/permissions";

export default function WorkflowDefinitionsPage() {
  const t = useTranslations("workflows");
  return (
    <RequirePermission code={PERM.workflowDefinitionRead}>
      <PageHeader title={t("definitions")} description={t("definitionsSubtitle")} />
      <DefinitionsView />
    </RequirePermission>
  );
}
