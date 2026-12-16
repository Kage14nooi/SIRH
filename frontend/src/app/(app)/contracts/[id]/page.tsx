"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { use } from "react";
import { RequirePermission } from "@/components/layout/forbidden";
import { PageHeader } from "@/components/layout/page-header";
import { Alert } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import { useSession } from "@/features/auth/session";
import { contractDetailApi } from "@/features/contracts/api";
import { SalaryCard } from "@/features/contracts/components/salary-card";
import { TermsCard } from "@/features/contracts/components/terms-card";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { PERM } from "@/lib/permissions";

export default function ContractPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const t = useTranslations("contracts");
  const { can, company } = useSession();
  const errorMessage = useApiErrorMessage();
  const query = useQuery({ queryKey: ["contract", id, company?.id], queryFn: () => contractDetailApi.get(id) });
  const c = query.data;

  return (
    <RequirePermission code={PERM.contractRead}>
      <Link href="/contracts" className="mb-4 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft className="size-4" aria-hidden /> {t("title")}
      </Link>
      {query.isLoading ? (
        <Skeleton className="h-40 w-full" />
      ) : query.isError || !c ? (
        <Alert variant="destructive">{errorMessage(query.error)}</Alert>
      ) : (
        <>
          <PageHeader title={`${c.contract_type.label} · ${c.employee.name}`} description={`${c.start_date} → ${c.end_date ?? t("openEnded")}`} />
          <div className="space-y-6">
            <TermsCard contract={c} />
            {can(PERM.salaryRead) && <SalaryCard contract={c} />}
          </div>
        </>
      )}
    </RequirePermission>
  );
}
