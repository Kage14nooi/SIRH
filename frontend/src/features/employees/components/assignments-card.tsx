"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRightLeft } from "lucide-react";
import { useTranslations } from "next-intl";
import * as React from "react";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input, NativeSelect } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useSession } from "@/features/auth/session";
import { organizationApi } from "@/features/organization/api";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { PERM } from "@/lib/permissions";
import type { EmployeeDetail } from "@/types/domain";
import { employeeDetailApi } from "../api";

export function AssignmentsCard({ employee }: { employee: EmployeeDetail }) {
  const t = useTranslations("employees.detail");
  const tc = useTranslations("common");
  const { can, company } = useSession();
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const [open, setOpen] = React.useState(false);
  const [f, setF] = React.useState({ establishment: "", department: "", position: "", manager: "", from: "" });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF((s) => ({ ...s, [k]: e.target.value }));
  const manage = can(PERM.employeeManage) && employee.status !== "exited" && employee.status !== "candidate";

  const history = useQuery({ queryKey: ["employee", employee.id, "assignments"], queryFn: () => employeeDetailApi.assignments(employee.id) });
  const options = useQuery({
    queryKey: ["assign-form", company?.id],
    enabled: open,
    queryFn: async () => ({
      establishments: (await employeeDetailApi.establishments()).results,
      departments: (await organizationApi.departments()).results.filter((d) => d.is_active),
      positions: can(PERM.positionRead) ? (await organizationApi.positions()).results.filter((p) => p.is_active) : [],
      managers: (await employeeDetailApi.managers()).results.filter((m) => m.status !== "exited" && m.id !== employee.id),
    }),
  });

  const mutation = useMutation({
    mutationFn: () =>
      employeeDetailApi.assign(employee.id, {
        establishment: f.establishment,
        department: f.department,
        position: f.position,
        manager: f.manager || null,
        valid_from: f.from,
      }),
    onSuccess: () => {
      toast.success(t("assigned"));
      void queryClient.invalidateQueries({ queryKey: ["employee", employee.id] });
      void queryClient.invalidateQueries({ queryKey: ["employees"] });
      setOpen(false);
    },
  });
  const valid = f.establishment && f.department && f.position && f.from;

  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between space-y-0">
        <CardTitle>{t("assignments")}</CardTitle>
        {manage && (
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              setF({ establishment: "", department: "", position: "", manager: "", from: "" });
              mutation.reset();
              setOpen(true);
            }}
          >
            <ArrowRightLeft aria-hidden /> {t("newAssignment")}
          </Button>
        )}
      </CardHeader>
      <CardContent>
        {history.isLoading ? (
          <Skeleton className="h-20 w-full" />
        ) : !history.data?.length ? (
          <p className="text-sm text-muted-foreground">{t("noAssignment")}</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t("period")}</TableHead>
                <TableHead>{t("establishment")}</TableHead>
                <TableHead>{t("department")}</TableHead>
                <TableHead>{t("position")}</TableHead>
                <TableHead>{t("manager")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {history.data.map((a) => (
                <TableRow key={a.valid_from}>
                  <TableCell>
                    {a.valid_from} → {a.valid_to ?? t("ongoing")}
                  </TableCell>
                  <TableCell>{a.establishment.name}</TableCell>
                  <TableCell>{a.department.name}</TableCell>
                  <TableCell>{a.position.title}</TableCell>
                  <TableCell>{a.manager?.name ?? "—"}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent closeLabel={tc("close")}>
          <DialogHeader>
            <DialogTitle>{t("newAssignment")}</DialogTitle>
          </DialogHeader>
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              if (valid) mutation.mutate();
            }}
          >
            {mutation.isError && <Alert variant="destructive">{errorMessage(mutation.error)}</Alert>}
            <Field label={t("establishment")} htmlFor="as-est" required>
              <NativeSelect id="as-est" value={f.establishment} onChange={set("establishment")}>
                <option value="">{t("choose")}</option>
                {options.data?.establishments.map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.code} · {x.name}
                  </option>
                ))}
              </NativeSelect>
            </Field>
            <Field label={t("department")} htmlFor="as-dep" required>
              <NativeSelect id="as-dep" value={f.department} onChange={set("department")}>
                <option value="">{t("choose")}</option>
                {options.data?.departments.map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.code} · {x.name}
                  </option>
                ))}
              </NativeSelect>
            </Field>
            <Field label={t("position")} htmlFor="as-pos" required>
              <NativeSelect id="as-pos" value={f.position} onChange={set("position")}>
                <option value="">{t("choose")}</option>
                {options.data?.positions.map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.code} · {x.title}
                  </option>
                ))}
              </NativeSelect>
            </Field>
            <Field label={t("manager")} htmlFor="as-mgr">
              <NativeSelect id="as-mgr" value={f.manager} onChange={set("manager")}>
                <option value="">{t("noManager")}</option>
                {options.data?.managers.map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.matricule} · {x.first_name} {x.last_name}
                  </option>
                ))}
              </NativeSelect>
            </Field>
            <Field label={t("effectiveFrom")} htmlFor="as-from" required>
              <Input id="as-from" type="date" value={f.from} onChange={set("from")} />
            </Field>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setOpen(false)}>
                {tc("cancel")}
              </Button>
              <Button type="submit" loading={mutation.isPending} disabled={!valid}>
                {tc("confirm")}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </Card>
  );
}
