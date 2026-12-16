"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarPlus } from "lucide-react";
import { useTranslations } from "next-intl";
import * as React from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input, NativeSelect } from "@/components/ui/input";
import { useSession } from "@/features/auth/session";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { leavesApi } from "../api";

const EMPTY = { type: "", start: "", end: "", days: "", reason: "" };

/** Poser une demande pour soi. Les jours décomptés sont saisis (aucun calendrier de jours ouvrés n'est codé) ;
 *  le backend valide période, pas de 0,5, chevauchement et solde disponible. */
export function RequestDialog() {
  const t = useTranslations("leaves");
  const tc = useTranslations("common");
  const { company } = useSession();
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();
  const [open, setOpen] = React.useState(false);
  const [f, setF] = React.useState(EMPTY);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF((s) => ({ ...s, [k]: e.target.value }));

  const types = useQuery({ queryKey: ["leaves", "types", company?.id], queryFn: leavesApi.types, enabled: open });
  const mutation = useMutation({
    mutationFn: () =>
      leavesApi.create({ leave_type: f.type, start_date: f.start, end_date: f.end || f.start, days: f.days, reason: f.reason.trim() || undefined }),
    onSuccess: () => {
      toast.success(t("requested"));
      void queryClient.invalidateQueries({ queryKey: ["leaves"] });
      void queryClient.invalidateQueries({ queryKey: ["workflow"] });
      setOpen(false);
      setF(EMPTY);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const daysValid = Number(f.days) > 0 && (Number(f.days) * 2) % 1 === 0;
  const valid = f.type && f.start && (!f.end || f.end >= f.start) && daysValid;

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button>
          <CalendarPlus aria-hidden /> {t("newRequest")}
        </Button>
      </DialogTrigger>
      <DialogContent closeLabel={tc("close")}>
        <DialogHeader>
          <DialogTitle>{t("newRequest")}</DialogTitle>
          <DialogDescription>{t("newRequestHint")}</DialogDescription>
        </DialogHeader>
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (valid) mutation.mutate();
          }}
        >
          <Field label={t("type")} htmlFor="lv-type" required>
            <NativeSelect id="lv-type" value={f.type} onChange={set("type")}>
              <option value="">—</option>
              {types.data?.results.filter((x) => x.is_active).map((x) => (
                <option key={x.id} value={x.id}>{x.label}</option>
              ))}
            </NativeSelect>
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label={t("startDate")} htmlFor="lv-start" required>
              <Input id="lv-start" type="date" value={f.start} onChange={set("start")} />
            </Field>
            <Field label={t("endDate")} htmlFor="lv-end" hint={t("endDateHint")}>
              <Input id="lv-end" type="date" min={f.start || undefined} value={f.end} onChange={set("end")} />
            </Field>
          </div>
          <Field label={t("days")} htmlFor="lv-days" hint={t("daysHint")} required>
            <Input id="lv-days" type="number" inputMode="decimal" min="0.5" step="0.5" value={f.days} onChange={set("days")} />
          </Field>
          <Field label={t("reason")} htmlFor="lv-reason" hint={t("reasonHint")}>
            <Input id="lv-reason" maxLength={255} value={f.reason} onChange={set("reason")} />
          </Field>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>
              {tc("cancel")}
            </Button>
            <Button type="submit" loading={mutation.isPending} disabled={!valid}>
              {t("submit")}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
