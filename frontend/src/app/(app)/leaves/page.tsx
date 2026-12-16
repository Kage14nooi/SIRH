"use client";

import { useTranslations } from "next-intl";
import Link from "next/link";
import { RequirePermission } from "@/components/layout/forbidden";
import { PageHeader } from "@/components/layout/page-header";
import { useSession } from "@/features/auth/session";
import { MyBalances } from "@/features/leaves/components/my-balances";
import { MyRequests } from "@/features/leaves/components/my-requests";
import { RequestDialog } from "@/features/leaves/components/request-dialog";
import { PERM } from "@/lib/permissions";

export default function LeavesPage() {
  const t = useTranslations("leaves");
  const { can } = useSession();
  const links = [
    { href: "/leaves/team", label: t("team"), show: can(PERM.leaveRequestRead) },
    { href: "/leaves/balances", label: t("balances"), show: can(PERM.leaveBalanceRead) },
    { href: "/leaves/types", label: t("types"), show: can(PERM.leaveTypeManage) },
  ].filter((l) => l.show);
  return (
    <RequirePermission code={PERM.leaveRequestCreate}>
      <PageHeader title={t("title")} description={t("subtitle")} actions={<RequestDialog />} />
      {links.length > 0 && (
        <nav aria-label={t("sections")} className="mb-6 flex flex-wrap gap-4 text-sm">
          {links.map((l) => (
            <Link key={l.href} className="underline underline-offset-4" href={l.href}>{l.label}</Link>
          ))}
        </nav>
      )}
      <div className="space-y-8">
        <section aria-labelledby="my-balances">
          <h2 id="my-balances" className="mb-3 text-lg font-semibold">{t("myBalances")}</h2>
          <MyBalances />
        </section>
        <section aria-labelledby="my-requests">
          <h2 id="my-requests" className="mb-3 text-lg font-semibold">{t("myRequests")}</h2>
          <MyRequests />
        </section>
      </div>
    </RequirePermission>
  );
}
