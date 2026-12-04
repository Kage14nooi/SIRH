"use client";

import { useTranslations } from "next-intl";
import { Suspense } from "react";
import { RequirePermission } from "@/components/layout/forbidden";
import { PageHeader } from "@/components/layout/page-header";
import { MembersTable } from "@/features/users/components/members-table";
import { PERM } from "@/lib/permissions";

export default function UsersPage() {
  const t = useTranslations("users");
  return (
    <RequirePermission code={PERM.membershipsRead}>
      <PageHeader title={t("title")} description={t("subtitle")} />
      <Suspense>
        <MembersTable />
      </Suspense>
    </RequirePermission>
  );
}
