"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import * as React from "react";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, NativeSelect } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useSession } from "@/features/auth/session";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { PERM } from "@/lib/permissions";
import { organizationApi } from "../api";

interface Row {
  id: string;
  code: string;
  label: string;
  parent?: string | null;
  is_active: boolean;
}

/** Liste + création rapide, partagée par les départements (avec parent) et les postes. */
export function CatalogueCard({ kind }: { kind: "departments" | "positions" }) {
  const t = useTranslations("organization");
  const tc = useTranslations("common");
  const { can, company } = useSession();
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const isDept = kind === "departments";
  const manage = can(isDept ? PERM.departmentManage : PERM.positionManage);
  const [code, setCode] = React.useState("");
  const [label, setLabel] = React.useState("");
  const [parent, setParent] = React.useState("");

  const query = useQuery({
    queryKey: ["organization", kind, company?.id],
    queryFn: async (): Promise<Row[]> =>
      isDept
        ? (await organizationApi.departments()).results.map((d) => ({ id: d.id, code: d.code, label: d.name, parent: d.parent, is_active: d.is_active }))
        : (await organizationApi.positions()).results.map((p) => ({ id: p.id, code: p.code, label: p.title, is_active: p.is_active })),
  });
  const rows = query.data ?? [];
  const byId = new Map(rows.map((r) => [r.id, r]));

  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["organization", kind] });
  const create = useMutation({
    mutationFn: async (): Promise<void> => {
      if (isDept) await organizationApi.createDepartment({ code, name: label, parent: parent || null });
      else await organizationApi.createPosition({ code, title: label });
    },
    onSuccess: () => {
      toast.success(t("created"));
      setCode("");
      setLabel("");
      setParent("");
      refresh();
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const toggle = useMutation({
    mutationFn: async (r: Row): Promise<void> => {
      if (isDept) await organizationApi.setDepartmentActive(r.id, !r.is_active);
      else await organizationApi.setPositionActive(r.id, !r.is_active);
    },
    onSuccess: refresh,
    onError: (err) => toast.error(errorMessage(err)),
  });

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t(isDept ? "departments" : "positions")}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        {manage && (
          <form
            className="flex flex-col gap-2 sm:flex-row"
            onSubmit={(e) => {
              e.preventDefault();
              if (code.trim() && label.trim()) create.mutate();
            }}
          >
            <Input aria-label={t("code")} placeholder={t("code")} className="sm:w-32" maxLength={30} value={code} onChange={(e) => setCode(e.target.value)} />
            <Input aria-label={t("label")} placeholder={t("label")} maxLength={150} value={label} onChange={(e) => setLabel(e.target.value)} />
            {isDept && (
              <NativeSelect aria-label={t("parent")} className="sm:w-48" value={parent} onChange={(e) => setParent(e.target.value)}>
                <option value="">{t("noParent")}</option>
                {rows.filter((r) => r.is_active).map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.code} · {r.label}
                  </option>
                ))}
              </NativeSelect>
            )}
            <Button type="submit" loading={create.isPending} disabled={!code.trim() || !label.trim()}>
              {tc("create")}
            </Button>
          </form>
        )}
        {query.isLoading ? (
          <Skeleton className="h-24 w-full" />
        ) : query.isError ? (
          <Alert variant="destructive">{errorMessage(query.error)}</Alert>
        ) : rows.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t("empty")}</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t("code")}</TableHead>
                <TableHead>{t("label")}</TableHead>
                {isDept && <TableHead>{t("parent")}</TableHead>}
                <TableHead>{tc("status")}</TableHead>
                {manage && <TableHead className="sr-only">{tc("actions")}</TableHead>}
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((r) => (
                <TableRow key={r.id}>
                  <TableCell className="font-mono text-sm">{r.code}</TableCell>
                  <TableCell className="font-medium">{r.label}</TableCell>
                  {isDept && <TableCell>{r.parent ? (byId.get(r.parent)?.label ?? "—") : "—"}</TableCell>}
                  <TableCell>
                    <Badge variant={r.is_active ? "success" : "neutral"}>{t(r.is_active ? "active" : "inactive")}</Badge>
                  </TableCell>
                  {manage && (
                    <TableCell className="text-right">
                      <Button variant="ghost" size="sm" onClick={() => toggle.mutate(r)} disabled={toggle.isPending}>
                        {t(r.is_active ? "deactivate" : "activate")}
                      </Button>
                    </TableCell>
                  )}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}
