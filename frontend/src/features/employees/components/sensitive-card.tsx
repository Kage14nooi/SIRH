"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound } from "lucide-react";
import { useTranslations } from "next-intl";
import * as React from "react";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useSession } from "@/features/auth/session";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { PERM } from "@/lib/permissions";
import type { MaskedValue } from "@/types/domain";
import { employeeDetailApi } from "../api";

/** Données sensibles : le serveur ne renvoie JAMAIS la valeur en clair (indicateur « renseigné » et 4 derniers caractères).
 *  La saisie est envoyée telle quelle au serveur, qui la chiffre ; le champ n'est pas pré-rempli. */
export function SensitiveCard({ employeeId, exited }: { employeeId: string; exited: boolean }) {
  const t = useTranslations("employees.detail");
  const tc = useTranslations("common");
  const { can } = useSession();
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const [open, setOpen] = React.useState(false);
  const [nid, setNid] = React.useState("");
  const [iban, setIban] = React.useState("");
  const manage = can(PERM.sensitiveManage) && !exited;

  const query = useQuery({ queryKey: ["employee", employeeId, "sensitive"], queryFn: () => employeeDetailApi.sensitive(employeeId) });
  const mutation = useMutation({
    mutationFn: () => employeeDetailApi.setSensitive(employeeId, { ...(nid.trim() ? { national_id: nid.trim() } : {}), ...(iban.trim() ? { iban: iban.trim() } : {}) }),
    onSuccess: () => {
      toast.success(t("sensitiveSaved"));
      void queryClient.invalidateQueries({ queryKey: ["employee", employeeId, "sensitive"] });
      setOpen(false);
      setNid("");
      setIban("");
    },
  });

  const show = (label: string, v?: MaskedValue) => (
    <div>
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="flex items-center gap-2 font-medium">
        {v?.set ? <span className="font-mono">•••• {v.last4}</span> : "—"}
        {v?.set && <Badge variant="success">{t("provided")}</Badge>}
      </dd>
    </div>
  );

  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between space-y-0">
        <CardTitle>{t("sensitive")}</CardTitle>
        {manage && (
          <Button variant="outline" size="sm" onClick={() => { mutation.reset(); setOpen(true); }}>
            <KeyRound aria-hidden /> {t("enter")}
          </Button>
        )}
      </CardHeader>
      <CardContent>
        {query.isLoading ? (
          <Skeleton className="h-12 w-full" />
        ) : query.isError ? (
          <Alert variant="destructive">{errorMessage(query.error)}</Alert>
        ) : (
          <dl className="grid gap-x-8 gap-y-3 sm:grid-cols-2">
            {show(t("nationalId"), query.data?.national_id)}
            {show(t("iban"), query.data?.iban)}
          </dl>
        )}
      </CardContent>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent closeLabel={tc("close")}>
          <DialogHeader>
            <DialogTitle>{t("sensitive")}</DialogTitle>
            <DialogDescription>{t("sensitiveHint")}</DialogDescription>
          </DialogHeader>
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); mutation.mutate(); }}>
            {mutation.isError && <Alert variant="destructive">{errorMessage(mutation.error)}</Alert>}
            <Field label={t("nationalId")} htmlFor="sv-nid">
              <Input id="sv-nid" autoComplete="off" value={nid} onChange={(e) => setNid(e.target.value)} />
            </Field>
            <Field label={t("iban")} htmlFor="sv-iban">
              <Input id="sv-iban" autoComplete="off" value={iban} onChange={(e) => setIban(e.target.value)} />
            </Field>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setOpen(false)}>
                {tc("cancel")}
              </Button>
              <Button type="submit" loading={mutation.isPending} disabled={!nid.trim() && !iban.trim()}>
                {tc("save")}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </Card>
  );
}
