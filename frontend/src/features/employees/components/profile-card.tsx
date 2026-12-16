"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Pencil } from "lucide-react";
import { useTranslations } from "next-intl";
import * as React from "react";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { useSession } from "@/features/auth/session";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { PERM } from "@/lib/permissions";
import type { EmployeeDetail } from "@/types/domain";
import { employeeDetailApi } from "../api";

const FIELDS = ["first_name", "last_name", "work_email", "phone", "address_line", "postal_code", "city"] as const;
type FieldKey = (typeof FIELDS)[number];

export function ProfileCard({ employee }: { employee: EmployeeDetail }) {
  const t = useTranslations("employees");
  const td = useTranslations("employees.detail");
  const tc = useTranslations("common");
  const { can } = useSession();
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const [open, setOpen] = React.useState(false);
  const [form, setForm] = React.useState<Record<FieldKey, string>>(() => seed(employee));
  const editable = can(PERM.employeeManage) && employee.status !== "exited";
  const labels: Record<FieldKey, string> = {
    first_name: t("firstName"),
    last_name: t("lastName"),
    work_email: t("workEmail"),
    phone: td("phone"),
    address_line: td("addressLine"),
    postal_code: td("postalCode"),
    city: td("city"),
  };

  const mutation = useMutation({
    mutationFn: () => {
      const body: Record<string, unknown> = { version: employee.version };
      for (const k of FIELDS) body[k] = form[k].trim() === "" && k !== "first_name" && k !== "last_name" ? null : form[k].trim();
      return employeeDetailApi.update(employee.id, body);
    },
    onSuccess: () => {
      toast.success(t("updated"));
      void queryClient.invalidateQueries({ queryKey: ["employee", employee.id] });
      void queryClient.invalidateQueries({ queryKey: ["employees"] });
      setOpen(false);
    },
  });

  const rows: [string, string | null][] = [
    [t("workEmail"), employee.work_email],
    [td("phone"), employee.phone],
    [td("address"), [employee.address_line, employee.postal_code, employee.city].filter(Boolean).join(", ") || null],
    [t("hireDate"), employee.hire_date],
    [t("exitDate"), employee.exit_date],
    [t("exitReason"), employee.exit_reason],
  ];

  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between space-y-0">
        <CardTitle>{td("profile")}</CardTitle>
        {editable && (
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              setForm(seed(employee));
              mutation.reset();
              setOpen(true);
            }}
          >
            <Pencil aria-hidden /> {tc("edit")}
          </Button>
        )}
      </CardHeader>
      <CardContent>
        <dl className="grid gap-x-8 gap-y-3 sm:grid-cols-2">
          {rows.map(([label, value]) => (
            <div key={label}>
              <dt className="text-sm text-muted-foreground">{label}</dt>
              <dd className="font-medium">{value ?? "—"}</dd>
            </div>
          ))}
        </dl>
      </CardContent>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent closeLabel={tc("close")}>
          <DialogHeader>
            <DialogTitle>{td("editProfile")}</DialogTitle>
          </DialogHeader>
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              mutation.mutate();
            }}
          >
            {mutation.isError && <Alert variant="destructive">{errorMessage(mutation.error)}</Alert>}
            {FIELDS.map((k) => (
              <Field key={k} label={labels[k]} htmlFor={`pf-${k}`}>
                <Input id={`pf-${k}`} value={form[k]} onChange={(e) => setForm((s) => ({ ...s, [k]: e.target.value }))} />
              </Field>
            ))}
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setOpen(false)}>
                {tc("cancel")}
              </Button>
              <Button type="submit" loading={mutation.isPending}>
                {tc("save")}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </Card>
  );
}

function seed(e: EmployeeDetail): Record<FieldKey, string> {
  return {
    first_name: e.first_name,
    last_name: e.last_name,
    work_email: e.work_email ?? "",
    phone: e.phone ?? "",
    address_line: e.address_line ?? "",
    postal_code: e.postal_code ?? "",
    city: e.city ?? "",
  };
}

