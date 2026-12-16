"use client";

import { useTranslations } from "next-intl";
import Link from "next/link";
import { Suspense } from "react";
import { RequirePermission } from "@/components/layout/forbidden";
import { PageHeader } from "@/components/layout/page-header";
import { useSession } from "@/features/auth/session";
import { ContractsTable } from "@/features/contracts/components/contracts-table";
import { PERM } from "@/lib/permissions";

export default function ContractsPage() {
  const t = useTranslations("contracts");
  const { can } = useSession();
  return (
    <RequirePermission code={PERM.contractRead}>
      <PageHeader
        title={t("title")}
        description={t("subtitle")}
        actions={can(PERM.contractTypeRead) ? <Link className="text-sm underline underline-offset-4" href="/contracts/types">{t("manageTypes")}</Link> : undefined}
      />
      <Suspense>
        <ContractsTable />
      </Suspense>
    </RequirePermission>
  );
}
