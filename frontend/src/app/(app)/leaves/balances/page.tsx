"use client";

import { useTranslations } from "next-intl";
import { RequirePermission } from "@/components/layout/forbidden";
import { PageHeader } from "@/components/layout/page-header";
import { BalancesAdmin } from "@/features/leaves/components/balances-admin";
import { PERM } from "@/lib/permissions";

export default function LeaveBalancesPage() {
  const t = useTranslations("leaves");
  return (
    <RequirePermission code={PERM.leaveBalanceRead}>
      <PageHeader title={t("balances")} description={t("balancesSubtitle")} />
      <div className="space-y-4">
        <BalancesAdmin />
      </div>
    </RequirePermission>
  );
}
