"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { use } from "react";
import { RequirePermission } from "@/components/layout/forbidden";
import { PageHeader } from "@/components/layout/page-header";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { useSession } from "@/features/auth/session";
import { employeeDetailApi } from "@/features/employees/api";
import { AssignmentsCard } from "@/features/employees/components/assignments-card";
import { EmployeeContractsCard } from "@/features/employees/components/employee-contracts-card";
import { ProfileCard } from "@/features/employees/components/profile-card";
import { SensitiveCard } from "@/features/employees/components/sensitive-card";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { PERM } from "@/lib/permissions";

export default function EmployeePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const t = useTranslations("employees");
  const { can, company } = useSession();
  const errorMessage = useApiErrorMessage();
  const query = useQuery({ queryKey: ["employee", id, company?.id], queryFn: () => employeeDetailApi.get(id) });
  const e = query.data;

  return (
    <RequirePermission code={PERM.employeeRead}>
      <Link href="/employees" className="mb-4 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft className="size-4" aria-hidden /> {t("title")}
      </Link>
      {query.isLoading ? (
        <Skeleton className="h-40 w-full" />
      ) : query.isError || !e ? (
        <Alert variant="destructive">{errorMessage(query.error)}</Alert>
      ) : (
        <>
          <PageHeader
            title={`${e.first_name} ${e.last_name}`}
            description={`${e.matricule}`}
            actions={<Badge>{t(`statuses.${e.status}`)}</Badge>}
          />
          <div className="space-y-6">
            <ProfileCard employee={e} />
            <AssignmentsCard employee={e} />
            {can(PERM.sensitiveRead) && <SensitiveCard employeeId={e.id} exited={e.status === "exited"} />}
            <EmployeeContractsCard employeeId={e.id} />
          </div>
        </>
      )}
    </RequirePermission>
  );
}
