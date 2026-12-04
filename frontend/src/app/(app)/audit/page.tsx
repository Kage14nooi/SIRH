"use client";

import { useTranslations } from "next-intl";
import { Suspense } from "react";
import { RequirePermission } from "@/components/layout/forbidden";
import { PageHeader } from "@/components/layout/page-header";
import { AuditTable } from "@/features/audit/components/audit-table";
import { PERM } from "@/lib/permissions";

export default function AuditPage() {
  const t = useTranslations("audit");
  return (
    <RequirePermission code={PERM.auditRead}>
      <PageHeader title={t("title")} description={t("subtitle")} />
      <Suspense>
        <AuditTable />
      </Suspense>
    </RequirePermission>
  );
}
