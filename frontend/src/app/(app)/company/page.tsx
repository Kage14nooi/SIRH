"use client";

import { useTranslations } from "next-intl";
import { Suspense } from "react";
import { PageHeader } from "@/components/layout/page-header";
import { RequirePermission } from "@/components/layout/forbidden";
import { CompanyCard } from "@/features/company/components/company-card";
import { EstablishmentsTable } from "@/features/company/components/establishments-table";
import { PERM } from "@/lib/permissions";

export default function CompanyPage() {
  const t = useTranslations("company");
  return (
    <RequirePermission code={PERM.companyRead}>
      <PageHeader title={t("title")} description={t("subtitle")} />
      <div className="space-y-8">
        <CompanyCard />
        <Suspense>
          <EstablishmentsTable />
        </Suspense>
      </div>
    </RequirePermission>
  );
}
