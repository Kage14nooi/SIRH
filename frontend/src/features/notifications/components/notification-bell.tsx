"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useSession } from "@/features/auth/session";
import { PERM } from "@/lib/permissions";
import type { AppNotification } from "@/types/domain";
import { notificationsApi } from "../api";
import { isKnownKind, kindKey, targetHref } from "../kinds";

const REFRESH_MS = 60_000; // pas de temps réel : rafraîchissement périodique, léger (un compteur)

function NotificationText({ n }: { n: AppNotification }) {
  const t = useTranslations("notifications");
  const request = n.params.code === "leave.request" ? t("requestLeave") : t("requestGeneric");
  return <span>{isKnownKind(n.kind) ? t(`kinds.${kindKey(n.kind)}`, { request, from: String(n.params.valid_from ?? ""), to: String(n.params.valid_to ?? "") }) : t("kinds.generic")}</span>;
}

export function NotificationBell() {
  const t = useTranslations("notifications");
  const { can, company } = useSession();
  const router = useRouter();
  const queryClient = useQueryClient();
  const allowed = can(PERM.notificationsInbox);

  const count = useQuery({
    queryKey: ["notifications", "count", company?.id],
    queryFn: notificationsApi.unreadCount,
    enabled: allowed,
    refetchInterval: REFRESH_MS,
  });
  const list = useQuery({ queryKey: ["notifications", "list", company?.id], queryFn: notificationsApi.list, enabled: allowed });
  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["notifications"] });
  const read = useMutation({ mutationFn: notificationsApi.markRead, onSuccess: refresh });
  const readAll = useMutation({ mutationFn: notificationsApi.markAllRead, onSuccess: refresh });

  if (!allowed) return null;
  const unread = count.data?.unread ?? 0;
  return (
    <DropdownMenu onOpenChange={(open) => open && refresh()}>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="icon" className="relative" aria-label={unread > 0 ? t("openWithCount", { count: unread }) : t("open")}>
          <Bell aria-hidden />
          {unread > 0 && (
            <span aria-hidden className="absolute right-1.5 top-1.5 flex min-w-4 items-center justify-center rounded-full bg-destructive px-1 text-[10px] font-semibold leading-4 text-destructive-foreground">
              {unread > 9 ? "9+" : unread}
            </span>
          )}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-80 max-w-[calc(100vw-2rem)]">
        <DropdownMenuLabel className="flex items-center justify-between">
          <span>{t("title")}</span>
          {unread > 0 && (
            <button type="button" className="text-xs font-normal underline underline-offset-4" onClick={(e) => { e.preventDefault(); readAll.mutate(); }}>
              {t("markAllRead")}
            </button>
          )}
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        {!list.data?.results.length ? (
          <p className="px-2 py-6 text-center text-sm text-muted-foreground">{t("empty")}</p>
        ) : (
          list.data.results.map((n) => (
            <DropdownMenuItem
              key={n.id}
              className="flex-col items-start gap-0.5 whitespace-normal"
              onSelect={() => {
                if (!n.read_at) read.mutate(n.id);
                router.push(targetHref(n));
              }}
            >
              <span className={n.read_at ? "text-sm text-muted-foreground" : "text-sm font-medium"}>
                <NotificationText n={n} />
              </span>
              <span className="text-xs text-muted-foreground">{n.created_at.slice(0, 16).replace("T", " ")}</span>
            </DropdownMenuItem>
          ))
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
