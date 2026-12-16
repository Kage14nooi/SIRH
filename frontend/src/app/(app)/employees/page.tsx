"use client";

import { useTranslations } from "next-intl";
import { Suspense } from "react";
import { RequirePermission } from "@/components/layout/forbidden";
import { PageHeader } from "@/components/layout/page-header";
import { EmployeesTable } from "@/features/employees/components/employees-table";
import { PERM } from "@/lib/permissions";

export default function EmployeesPage() {
  const t = useTranslations("employees");
  return (
    <RequirePermission code={PERM.employeeRead}>
      <PageHeader title={t("title")} description={t("subtitle")} />
      <Suspense>
        <EmployeesTable />
      </Suspense>
    </RequirePermission>
  );
}
