"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useSession } from "@/features/auth/session";
import { api } from "@/lib/api/client";
import { PERM } from "@/lib/permissions";
import type { Contract, Paginated } from "@/types/domain";

export function EmployeeContractsCard({ employeeId }: { employeeId: string }) {
  const t = useTranslations("employees.detail");
  const tk = useTranslations("contracts");
  const { can } = useSession();
  const allowed = can(PERM.contractRead);
  const query = useQuery({
    queryKey: ["employee", employeeId, "contracts"],
    enabled: allowed,
    queryFn: () => api<Paginated<Contract>>("/contracts/", { query: { employee: employeeId, page_size: 50, ordering: "-start_date" } }),
  });
  if (!allowed) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("contracts")}</CardTitle>
      </CardHeader>
      <CardContent>
        {query.isLoading ? (
          <Skeleton className="h-16 w-full" />
        ) : !query.data?.results.length ? (
          <p className="text-sm text-muted-foreground">{t("noContract")}</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{tk("type")}</TableHead>
                <TableHead>{tk("startDate")}</TableHead>
                <TableHead>{tk("endDate")}</TableHead>
                <TableHead>{t("status")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {query.data.results.map((c) => (
                <TableRow key={c.id}>
                  <TableCell>
                    <Link className="font-medium underline-offset-4 hover:underline" href={`/contracts/${c.id}`}>
                      {c.contract_type.label}
                    </Link>
                  </TableCell>
                  <TableCell>{c.start_date}</TableCell>
                  <TableCell>{c.end_date ?? tk("openEnded")}</TableCell>
                  <TableCell>
                    <Badge variant={c.status === "active" ? "success" : "neutral"}>{tk(`statuses.${c.status}`)}</Badge>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}
