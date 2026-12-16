"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { Alert } from "@/components/ui/alert";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useSession } from "@/features/auth/session";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { leavesApi } from "../api";

/** Mes soldes : le « disponible » déduit déjà les jours réservés par les demandes en attente. */
export function MyBalances() {
  const t = useTranslations("leaves");
  const { company } = useSession();
  const errorMessage = useApiErrorMessage();
  const query = useQuery({ queryKey: ["leaves", "my-balances", company?.id], queryFn: leavesApi.myBalances });

  if (query.isLoading) return <Skeleton className="h-28 w-full" />;
  if (query.isError) return <Alert variant="destructive">{errorMessage(query.error)}</Alert>;
  if (!query.data?.length) return <Alert variant="info">{t("noBalances")}</Alert>;
  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
      {query.data.map((b) => (
        <Card key={b.leave_type}>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">{b.leave_type_code}</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-3xl font-semibold tabular-nums">{Number(b.available)}</p>
            <p className="text-xs text-muted-foreground">{t("availableDays")}</p>
            <p className="mt-2 text-xs text-muted-foreground">
              {t("balanceDetail", { balance: Number(b.balance), pending: Number(b.pending) })}
            </p>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
