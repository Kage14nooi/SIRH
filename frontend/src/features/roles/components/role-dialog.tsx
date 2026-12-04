"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import * as React from "react";
import { Controller, useForm } from "react-hook-form";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useSession } from "@/features/auth/session";
import { rolesApi } from "@/features/users/api";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { applyApiFieldErrors, useFieldMessage } from "@/lib/forms";
import type { PermissionInfo, Role } from "@/types/domain";
import { roleSchema, type RoleFormValues } from "../schemas";

interface RoleDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Absent : création. Présent : modification (rôle non système). */
  role?: Role;
}

function groupByModule(perms: PermissionInfo[]): [string, PermissionInfo[]][] {
  const map = new Map<string, PermissionInfo[]>();
  for (const p of perms) map.set(p.module, [...(map.get(p.module) ?? []), p]);
  return [...map.entries()];
}

export function RoleDialog({ open, onOpenChange, role }: RoleDialogProps) {
  const t = useTranslations("roles");
  const tc = useTranslations("common");
  const { company, permissions: mine } = useSession();
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const fm = useFieldMessage();

  const catalog = useQuery({ queryKey: ["permissions", company?.id], queryFn: rolesApi.permissions, enabled: open });
  const form = useForm<RoleFormValues>({
    resolver: zodResolver(roleSchema),
    values: { name: role?.name ?? "", permissions: role?.permissions ?? [] },
  });
  const e = form.formState.errors;

  const mutation = useMutation({
    mutationFn: (v: RoleFormValues) => (role ? rolesApi.update(role.id, v) : rolesApi.create(v)),
    onSuccess: () => {
      toast.success(role ? t("updated") : t("created"));
      void queryClient.invalidateQueries({ queryKey: ["roles"] });
      onOpenChange(false);
    },
    onError: (err) => void applyApiFieldErrors(err, form.setError),
  });
  const topError = mutation.isError && !Object.keys(e).length ? errorMessage(mutation.error) : null;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent closeLabel={tc("close")} className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>{role ? t("edit") : t("new")}</DialogTitle>
          <DialogDescription>{t("dialogDescription")}</DialogDescription>
        </DialogHeader>
        <form noValidate className="space-y-5" onSubmit={form.handleSubmit((v) => mutation.mutate(v))}>
          {topError && <Alert variant="destructive">{topError}</Alert>}
          <Field label={t("name")} htmlFor="role-name" required error={fm(e.name?.message)}>
            <Input id="role-name" aria-invalid={!!e.name} aria-describedby="role-name-msg" {...form.register("name")} />
          </Field>
          <fieldset className="space-y-3">
            <legend className="text-sm font-medium">{t("permissions")}</legend>
            <p className="text-xs text-muted-foreground">{t("escalationHint")}</p>
            {catalog.isLoading ? (
              <Skeleton className="h-40" />
            ) : (
              <Controller
                control={form.control}
                name="permissions"
                render={({ field }) => (
                  <div className="max-h-72 space-y-4 overflow-y-auto rounded-md border p-3">
                    {groupByModule(catalog.data ?? []).map(([module, items]) => (
                      <div key={module}>
                        <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">{module}</p>
                        <ul className="space-y-1.5">
                          {items.map((p) => {
                            const checked = field.value.includes(p.code);
                            const id = `perm-${p.code}`;
                            // Confort : l'API refuse d'accorder ce que l'on ne détient pas (anti-élévation).
                            const grantable = mine.includes(p.code) || checked;
                            return (
                              <li key={p.code} className="flex items-start gap-2.5">
                                <Checkbox
                                  id={id}
                                  checked={checked}
                                  disabled={!grantable}
                                  onCheckedChange={(v) =>
                                    field.onChange(v === true ? [...field.value, p.code] : field.value.filter((c) => c !== p.code))
                                  }
                                />
                                <label htmlFor={id} className="text-sm leading-tight">
                                  {p.description}
                                  <span className="block font-mono text-[11px] text-muted-foreground">{p.code}</span>
                                </label>
                              </li>
                            );
                          })}
                        </ul>
                      </div>
                    ))}
                  </div>
                )}
              />
            )}
          </fieldset>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              {tc("cancel")}
            </Button>
            <Button type="submit" loading={mutation.isPending}>
              {tc("save")}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
