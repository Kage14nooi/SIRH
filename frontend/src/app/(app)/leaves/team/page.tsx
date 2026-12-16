"use client";

import { useTranslations } from "next-intl";
import { Suspense } from "react";
import { RequirePermission } from "@/components/layout/forbidden";
import { PageHeader } from "@/components/layout/page-header";
import { TeamRequests } from "@/features/leaves/components/team-requests";
import { PERM } from "@/lib/permissions";

export default function LeavesTeamPage() {
  const t = useTranslations("leaves");
  return (
    <RequirePermission code={PERM.leaveRequestRead}>
      <PageHeader title={t("team")} description={t("teamSubtitle")} />
      <Suspense>
        <TeamRequests />
      </Suspense>
    </RequirePermission>
  );
}
