"use client";

import { useTranslations } from "next-intl";
import Link from "next/link";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { SessionProvider, useSession } from "@/features/auth/session";
import { useApiErrorMessage } from "@/lib/api/use-error-message";
import { Sidebar } from "./sidebar";
import { Topbar } from "./topbar";

function ShellBody({ children }: { children: React.ReactNode }) {
  const t = useTranslations("shell");
  const { status, error, refetch, logout, me } = useSession();
  const errorMessage = useApiErrorMessage();

  let content: React.ReactNode = children;
  if (status === "loading") {
    content = (
      <div className="space-y-4" aria-busy="true" aria-label={t("loading")}>
        <Skeleton className="h-9 w-64" />
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-28" />
          ))}
        </div>
        <Skeleton className="h-72" />
      </div>
    );
  } else if (status === "error") {
    content = (
      <Alert variant="destructive" title={t("loadError")}>
        <p>{error ? errorMessage(error) : null}</p>
        <Button variant="outline" size="sm" className="mt-3" onClick={refetch}>
          {t("retry")}
        </Button>
      </Alert>
    );
  } else if (status === "no-company") {
    content = (
      <Alert variant="warning" title={t("noCompanyTitle")}>
        <p>{t("noCompanyBody")}</p>
        <Button variant="outline" size="sm" className="mt-3" onClick={() => void logout()}>
          {t("signOut")}
        </Button>
      </Alert>
    );
  }

  return (
    <div className="flex min-h-dvh">
      <a
        href="#main"
        className="sr-only z-50 rounded-md bg-primary px-3 py-2 text-primary-foreground focus:not-sr-only focus:fixed focus:left-4 focus:top-4"
      >
        {t("skipToContent")}
      </a>
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar />
        <main id="main" className="flex-1 p-4 sm:p-6 lg:p-8">
          <div className="mx-auto w-full max-w-7xl">
            {/* Politique serveur : la 2FA est exigée pour les permissions sensibles de cet utilisateur. */}
            {status === "authenticated" && me?.two_factor_required && (
              <Alert variant="warning" title={t("twoFactorRequiredTitle")} className="mb-6">
                <p>{t("twoFactorRequiredBody")}</p>
                <Link href="/settings#security" className="mt-2 inline-block font-medium text-primary underline-offset-4 hover:underline">
                  {t("twoFactorRequiredAction")}
                </Link>
              </Alert>
            )}
            {content}
          </div>
        </main>
      </div>
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <SessionProvider>
      <ShellBody>{children}</ShellBody>
    </SessionProvider>
  );
}
