"use client";

import { useQuery } from "@tanstack/react-query";
import { Building2, History, UserCheck } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import Link from "next/link";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { auditApi } from "@/features/audit/api";
import { useSession } from "@/features/auth/session";
import { establishmentsApi } from "@/features/company/api";
import { membershipsApi } from "@/features/users/api";
import { NAV_ITEMS } from "@/lib/navigation";
import { PERM } from "@/lib/permissions";

function Kpi({ icon: Icon, label, value, loading, href }: { icon: typeof Building2; label: string; value: number | undefined; loading: boolean; href: string }) {
  return (
    <Card>
      <CardContent className="flex items-center gap-4 p-5">
        <span className="flex size-11 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
          <Icon className="size-5" aria-hidden />
        </span>
        <div className="min-w-0">
          <p className="text-sm text-muted-foreground">{label}</p>
          {loading ? <Skeleton className="mt-1 h-7 w-12" /> : <p className="text-2xl font-semibold tabular-nums">{value ?? "—"}</p>}
        </div>
        <Link href={href} className="ml-auto text-sm text-primary hover:underline" aria-label={label}>
          →
        </Link>
      </CardContent>
    </Card>
  );
}

/** Chaque bloc n'interroge l'API que si la permission correspondante est détenue (confort) ;
 *  le backend refuserait de toute façon. Aucune donnée métier n'est calculée côté client. */
export function Dashboard() {
  const t = useTranslations("dashboard");
  const tn = useTranslations("nav");
  const format = useFormatter();
  const { me, company, can } = useSession();
  const first = me?.first_name || me?.email.split("@")[0] || "";

  const establishments = useQuery({
    queryKey: ["establishments", company?.id, "count"],
    queryFn: () => establishmentsApi.list({ page: 1, page_size: 1 }),
    enabled: can(PERM.establishmentRead),
  });
  const members = useQuery({
    queryKey: ["memberships", company?.id, "active-count"],
    queryFn: () => membershipsApi.list({ page: 1, page_size: 1, status: "active" }),
    enabled: can(PERM.membershipsRead),
  });
  const audit = useQuery({
    queryKey: ["audit", company?.id, "recent"],
    queryFn: () => auditApi.list({ page: 1, page_size: 6 }),
    enabled: can(PERM.auditRead),
  });

  const planned = NAV_ITEMS.filter((i) => i.status === "planned");

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{t("welcome", { name: first })}</h1>
        <p className="mt-1 text-sm text-muted-foreground">{t("subtitle", { company: company?.name ?? "" })}</p>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {can(PERM.establishmentRead) && (
          <Kpi icon={Building2} label={t("kpi.establishments")} value={establishments.data?.count} loading={establishments.isLoading} href="/company" />
        )}
        {can(PERM.membershipsRead) && (
          <Kpi icon={UserCheck} label={t("kpi.activeMembers")} value={members.data?.count} loading={members.isLoading} href="/users" />
        )}
      </div>

      <div className="grid gap-6 xl:grid-cols-2">
        {can(PERM.auditRead) && (
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <History className="size-4" aria-hidden /> {t("recent.title")}
              </CardTitle>
              <CardDescription>{t("recent.description")}</CardDescription>
            </CardHeader>
            <CardContent>
              {audit.isLoading ? (
                <div className="space-y-2">
                  {Array.from({ length: 4 }).map((_, i) => (
                    <Skeleton key={i} className="h-9" />
                  ))}
                </div>
              ) : audit.data?.results.length ? (
                <ul className="divide-y">
                  {audit.data.results.map((e) => (
                    <li key={e.id} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                      <span className="truncate font-mono text-xs">{e.action}</span>
                      <time dateTime={e.occurred_at} className="shrink-0 text-xs text-muted-foreground">
                        {format.relativeTime(new Date(e.occurred_at))}
                      </time>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-muted-foreground">{t("recent.empty")}</p>
              )}
            </CardContent>
          </Card>
        )}

        <Card>
          <CardHeader>
            <CardTitle>{t("roadmap.title")}</CardTitle>
            <CardDescription>{t("roadmap.description")}</CardDescription>
          </CardHeader>
          <CardContent>
            <ul className="space-y-2">
              {planned.map((item) => (
                <li key={item.key} className="flex items-center gap-3 text-sm">
                  <item.icon className="size-4 text-muted-foreground" aria-hidden />
                  <span className="flex-1">{tn(`items.${item.key}`)}</span>
                  <Badge variant="neutral">{t("roadmap.phase", { phase: item.phase ?? 0 })}</Badge>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
