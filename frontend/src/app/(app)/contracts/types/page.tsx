"use client";

import { useTranslations } from "next-intl";
import { RequirePermission } from "@/components/layout/forbidden";
import { PageHeader } from "@/components/layout/page-header";
import { TypesManager } from "@/features/contracts/components/types-manager";
import { PERM } from "@/lib/permissions";

export default function ContractTypesPage() {
  const t = useTranslations("contractTypes");
  return (
    <RequirePermission code={PERM.contractTypeRead}>
      <PageHeader title={t("title")} description={t("subtitle")} />
      <TypesManager />
    </RequirePermission>
  );
}
