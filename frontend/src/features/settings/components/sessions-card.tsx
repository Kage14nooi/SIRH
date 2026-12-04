"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Laptop } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { authApi } from "@/features/auth/api";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { describeUserAgent } from "@/lib/user-agent";

export function SessionsCard() {
  const t = useTranslations("settings.sessions");
  const format = useFormatter();
  const queryClient = useQueryClient();
  const errorMessage = useApiErrorMessage();

  const query = useQuery({ queryKey: ["sessions"], queryFn: authApi.listSessions });
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["sessions"] });

  const revoke = useMutation({
    mutationFn: (id: string) => authApi.revokeSession(id),
    onSuccess: () => {
      toast.success(t("revoked"));
      void refresh();
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const revokeOthers = useMutation({
    mutationFn: authApi.revokeOtherSessions,
    onSuccess: (r) => {
      toast.success(t("revokedOthers", { count: r.revoked_sessions }));
      void refresh();
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const sessions = query.data ?? [];
  const others = sessions.filter((s) => !s.current).length;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Laptop className="size-4" aria-hidden /> {t("title")}
        </CardTitle>
        <CardDescription>{t("description")}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {query.isLoading ? (
          <Skeleton className="h-20" />
        ) : query.isError ? (
          <Alert variant="destructive">{errorMessage(query.error)}</Alert>
        ) : (
          <ul className="divide-y rounded-md border">
            {sessions.map((s) => {
              const { browser, os } = describeUserAgent(s.user_agent);
              const device = [browser, os].filter(Boolean).join(" · ") || t("unknownDevice");
              return (
                <li key={s.id} className="flex flex-col gap-2 p-3 sm:flex-row sm:items-center sm:justify-between">
                  <div className="min-w-0 space-y-0.5">
                    <p className="flex items-center gap-2 text-sm font-medium">
                      {device}
                      {s.current && <Badge variant="success">{t("current")}</Badge>}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      {s.ip_address ?? "—"} · {t("lastSeen")}{" "}
                      {format.dateTime(new Date(s.last_seen_at), { dateStyle: "medium", timeStyle: "short" })}
                    </p>
                  </div>
                  {!s.current && (
                    <Button variant="outline" size="sm" loading={revoke.isPending && revoke.variables === s.id} onClick={() => revoke.mutate(s.id)}>
                      {t("revoke")}
                    </Button>
                  )}
                </li>
              );
            })}
          </ul>
        )}
        <Button variant="outline" disabled={others === 0} loading={revokeOthers.isPending} onClick={() => revokeOthers.mutate()}>
          {t("revokeOthers")}
        </Button>
      </CardContent>
    </Card>
  );
}
