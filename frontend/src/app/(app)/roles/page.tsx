"use client";

import { useTranslations } from "next-intl";
import { RequirePermission } from "@/components/layout/forbidden";
import { PageHeader } from "@/components/layout/page-header";
import { RolesList } from "@/features/roles/components/roles-list";
import { PERM } from "@/lib/permissions";

export default function RolesPage() {
  const t = useTranslations("roles");
  return (
    <RequirePermission code={PERM.rolesRead}>
      <PageHeader title={t("title")} description={t("subtitle")} />
      <RolesList />
    </RequirePermission>
  );
}
