"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Lock, Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import * as React from "react";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { useSession } from "@/features/auth/session";
import { rolesApi } from "@/features/users/api";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { PERM } from "@/lib/permissions";
import type { Role } from "@/types/domain";
import { RoleDialog } from "./role-dialog";

export function RolesList() {
  const t = useTranslations("roles");
  const tc = useTranslations("common");
  const { can, company } = useSession();
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const manage = can(PERM.rolesManage);
  const [editing, setEditing] = React.useState<Role | "new" | null>(null);
  const [deleting, setDeleting] = React.useState<Role | null>(null);

  const query = useQuery({ queryKey: ["roles", company?.id], queryFn: rolesApi.list });
  const remove = useMutation({
    mutationFn: (r: Role) => rolesApi.remove(r.id),
    onSuccess: () => {
      toast.success(t("deleted"));
      void queryClient.invalidateQueries({ queryKey: ["roles"] });
    },
    onError: (err) => toast.error(errorMessage(err)),
    onSettled: () => setDeleting(null),
  });

  if (query.isLoading) return <Skeleton className="h-64" />;
  if (query.isError)
    return (
      <Alert variant="destructive" title={t("loadError")}>
        {errorMessage(query.error)}
      </Alert>
    );

  return (
    <div className="space-y-4">
      {manage && (
        <div className="flex justify-end">
          <Button onClick={() => setEditing("new")}>
            <Plus aria-hidden /> {t("new")}
          </Button>
        </div>
      )}
      <ul className="grid gap-4 lg:grid-cols-2">
        {query.data?.map((role) => (
          <li key={role.id}>
            <Card className="h-full">
              <CardHeader className="flex-row items-start justify-between gap-2 space-y-0">
                <div className="space-y-1.5">
                  <CardTitle className="flex items-center gap-2">
                    {role.name}
                    {role.is_system && (
                      <Badge variant="neutral">
                        <Lock className="mr-1 size-3" aria-hidden />
                        {t("system")}
                      </Badge>
                    )}
                  </CardTitle>
                  <p className="text-xs text-muted-foreground">{t("permissionCount", { count: role.permissions.length })}</p>
                </div>
                {manage && !role.is_system && (
                  <div className="flex gap-1">
                    <Button variant="ghost" size="icon" aria-label={`${tc("edit")} ${role.name}`} onClick={() => setEditing(role)}>
                      <Pencil aria-hidden />
                    </Button>
                    <Button variant="ghost" size="icon" aria-label={`${tc("delete")} ${role.name}`} onClick={() => setDeleting(role)}>
                      <Trash2 aria-hidden />
                    </Button>
                  </div>
                )}
              </CardHeader>
              <CardContent>
                {role.permissions.length === 0 ? (
                  <p className="text-sm text-muted-foreground">{t("noPermissions")}</p>
                ) : (
                  <ul className="flex flex-wrap gap-1.5">
                    {role.permissions.map((p) => (
                      <li key={p}>
                        <Badge variant="outline" className="font-mono text-[11px]">
                          {p}
                        </Badge>
                      </li>
                    ))}
                  </ul>
                )}
              </CardContent>
            </Card>
          </li>
        ))}
      </ul>

      {editing && (
        <RoleDialog
          open
          role={editing === "new" ? undefined : editing}
          onOpenChange={(o) => !o && setEditing(null)}
        />
      )}
      <Dialog open={!!deleting} onOpenChange={(o) => !o && setDeleting(null)}>
        <DialogContent closeLabel={tc("close")}>
          <DialogHeader>
            <DialogTitle>{t("deleteTitle")}</DialogTitle>
            <DialogDescription>{t("deleteBody", { name: deleting?.name ?? "" })}</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDeleting(null)}>
              {tc("cancel")}
            </Button>
            <Button variant="destructive" loading={remove.isPending} onClick={() => deleting && remove.mutate(deleting)}>
              {tc("delete")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
