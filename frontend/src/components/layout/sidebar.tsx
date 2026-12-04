"use client";

import { useTranslations } from "next-intl";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Skeleton } from "@/components/ui/skeleton";
import { useSession } from "@/features/auth/session";
import { visibleNav } from "@/lib/navigation";
import { cn } from "@/lib/utils";

export function Brand({ className }: { className?: string }) {
  const t = useTranslations("common");
  return (
    <Link href="/dashboard" className={cn("flex items-center gap-2.5 rounded-md px-2 py-1.5", className)}>
      <span className="flex size-8 items-center justify-center rounded-md bg-primary text-sm font-bold text-primary-foreground">
        S
      </span>
      <span className="text-base font-semibold tracking-tight">{t("appName")}</span>
    </Link>
  );
}

/** Navigation DYNAMIQUE : n'affiche que les entrées dont l'utilisateur a la permission.
 *  C'est du confort d'affichage — le backend refuse de toute façon les accès non autorisés. */
export function SidebarNav({ onNavigate }: { onNavigate?: () => void }) {
  const t = useTranslations("nav");
  const pathname = usePathname();
  const { status, permissions } = useSession();

  if (status === "loading") {
    return (
      <div className="space-y-3 px-3" aria-hidden>
        {Array.from({ length: 6 }).map((_, i) => (
          <Skeleton key={i} className="h-8 bg-sidebar-accent" />
        ))}
      </div>
    );
  }

  return (
    <nav aria-label={t("main")} className="space-y-6 px-3">
      {visibleNav(permissions).map((group) => (
        <div key={group.key}>
          <p className="mb-1.5 px-2 text-[11px] font-semibold uppercase tracking-wider text-sidebar-muted">
            {t(`groups.${group.key}`)}
          </p>
          <ul className="space-y-0.5">
            {group.items.map((item) => {
              const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
              const Icon = item.icon;
              return (
                <li key={item.key}>
                  <Link
                    href={item.href}
                    onClick={onNavigate}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "flex items-center gap-3 rounded-md px-2.5 py-2 text-sm font-medium transition-colors",
                      active
                        ? "bg-sidebar-accent text-sidebar-foreground"
                        : "text-sidebar-muted hover:bg-sidebar-accent/60 hover:text-sidebar-foreground",
                    )}
                  >
                    <Icon className="size-4 shrink-0" aria-hidden />
                    {t(`items.${item.key}`)}
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </nav>
  );
}

export function Sidebar() {
  return (
    <aside className="hidden w-64 shrink-0 flex-col border-r border-sidebar-border bg-sidebar text-sidebar-foreground lg:flex">
      <div className="flex h-16 items-center border-b border-sidebar-border px-4">
        <Brand />
      </div>
      <div className="flex-1 overflow-y-auto py-4">
        <SidebarNav />
      </div>
    </aside>
  );
}
