"use client";

import { useTranslations } from "next-intl";
import { RequirePermission } from "@/components/layout/forbidden";
import { PageHeader } from "@/components/layout/page-header";
import { LeaveTypesManager } from "@/features/leaves/components/types-manager";
import { PERM } from "@/lib/permissions";

export default function LeaveTypesPage() {
  const t = useTranslations("leaves");
  return (
    <RequirePermission code={PERM.leaveTypeManage}>
      <PageHeader title={t("types")} description={t("typesSubtitle")} />
      <LeaveTypesManager />
    </RequirePermission>
  );
}
