"use client";

import { useTranslations } from "next-intl";
import { RequirePermission } from "@/components/layout/forbidden";
import { PageHeader } from "@/components/layout/page-header";
import { useSession } from "@/features/auth/session";
import { CatalogueCard } from "@/features/organization/components/catalogue-card";
import { PERM } from "@/lib/permissions";

export default function OrganizationPage() {
  const t = useTranslations("organization");
  const { can } = useSession();
  return (
    <RequirePermission code={PERM.departmentRead}>
      <PageHeader title={t("title")} description={t("subtitle")} />
      <div className="space-y-6">
        <CatalogueCard kind="departments" />
        {can(PERM.positionRead) && <CatalogueCard kind="positions" />}
      </div>
    </RequirePermission>
  );
}
