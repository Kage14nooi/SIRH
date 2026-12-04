"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { UserPlus } from "lucide-react";
import { useTranslations } from "next-intl";
import * as React from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input, NativeSelect } from "@/components/ui/input";
import { useSession } from "@/features/auth/session";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { applyApiFieldErrors, useFieldMessage } from "@/lib/forms";
import { PERM } from "@/lib/permissions";
import { membershipsApi, rolesApi } from "../api";
import { inviteSchema, type InviteFormValues, type InviteValues } from "../schemas";

export function InviteDialog() {
  const t = useTranslations("users.invite");
  const tc = useTranslations("common");
  const ts = useTranslations("users");
  const [open, setOpen] = React.useState(false);
  const { can, company } = useSession();
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const fm = useFieldMessage();

  const roles = useQuery({
    queryKey: ["roles", company?.id],
    queryFn: rolesApi.list,
    enabled: open && can(PERM.rolesRead),
  });
  const form = useForm<InviteFormValues, unknown, InviteValues>({
    resolver: zodResolver(inviteSchema),
    defaultValues: { email: "", role_id: "" as unknown as number, scope_type: "company" },
  });
  const e = form.formState.errors;

  const mutation = useMutation({
    mutationFn: (v: InviteValues) => membershipsApi.invite(v),
    onSuccess: (m) => {
      toast.success(m.status === "invited" ? t("sentInvited", { email: m.user_email }) : t("sentActive", { email: m.user_email }));
      void queryClient.invalidateQueries({ queryKey: ["memberships"] });
      setOpen(false);
      form.reset();
    },
    onError: (err) => void applyApiFieldErrors(err, form.setError),
  });
  const topError = mutation.isError && !Object.keys(e).length ? errorMessage(mutation.error) : null;

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) {
          form.reset();
          mutation.reset();
        }
      }}
    >
      <DialogTrigger asChild>
        <Button>
          <UserPlus aria-hidden /> {t("title")}
        </Button>
      </DialogTrigger>
      <DialogContent closeLabel={tc("close")}>
        <DialogHeader>
          <DialogTitle>{t("title")}</DialogTitle>
          <DialogDescription>{t("description")}</DialogDescription>
        </DialogHeader>
        <form noValidate className="space-y-4" onSubmit={form.handleSubmit((v) => mutation.mutate(v))}>
          {topError && <Alert variant="destructive">{topError}</Alert>}
          <Field label={ts("email")} htmlFor="inv-email" required error={fm(e.email?.message)}>
            <Input id="inv-email" type="email" autoComplete="off" aria-invalid={!!e.email} aria-describedby="inv-email-msg" {...form.register("email")} />
          </Field>
          <Field label={ts("role")} htmlFor="inv-role" required error={fm(e.role_id?.message)}>
            <NativeSelect id="inv-role" aria-invalid={!!e.role_id} aria-describedby="inv-role-msg" disabled={roles.isLoading} {...form.register("role_id")}>
              <option value="">{t("chooseRole")}</option>
              {roles.data?.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name}
                </option>
              ))}
            </NativeSelect>
          </Field>
          <Field label={ts("scope")} htmlFor="inv-scope" hint={t("scopeHint")}>
            <NativeSelect id="inv-scope" aria-describedby="inv-scope-msg" {...form.register("scope_type")}>
              <option value="company">{ts("scopes.company")}</option>
              <option value="subordinates">{ts("scopes.subordinates")}</option>
              <option value="self">{ts("scopes.self")}</option>
            </NativeSelect>
          </Field>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>
              {tc("cancel")}
            </Button>
            <Button type="submit" loading={mutation.isPending}>
              {t("submit")}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
