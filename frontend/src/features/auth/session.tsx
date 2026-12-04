"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { usePathname, useRouter } from "next/navigation";
import * as React from "react";
import type { ApiError } from "@/lib/api/errors";
import { setSessionExpiredHandler } from "@/lib/api/client";
import {
  clearActiveCompanyId,
  getActiveCompanyId,
  setActiveCompanyId,
} from "@/lib/company-store";
import { can as canPermission } from "@/lib/permissions";
import type { Company, Me } from "@/types/domain";
import { authApi } from "./api";

export type SessionStatus = "loading" | "authenticated" | "no-company" | "error";

interface SessionValue {
  status: SessionStatus;
  me: Me | null;
  company: Company | null;
  permissions: readonly string[];
  error: ApiError | null;
  /** Confort d'affichage seulement : le backend est l'autorité. */
  can: (code: string | undefined) => boolean;
  switchCompany: (id: string) => void;
  logout: () => Promise<void>;
  refetch: () => void;
}

const SessionContext = React.createContext<SessionValue | null>(null);

export function useSession(): SessionValue {
  const value = React.useContext(SessionContext);
  if (!value) throw new Error("useSession doit être utilisé sous <SessionProvider>.");
  return value;
}

const EMPTY: readonly string[] = [];

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const queryClient = useQueryClient();
  const [companyId, setCompanyId] = React.useState<string | null | undefined>(undefined);

  // Lecture du cookie côté client uniquement (évite l'écart serveur/client à l'hydratation).
  React.useEffect(() => setCompanyId(getActiveCompanyId()), []);

  const toLogin = React.useCallback(() => {
    queryClient.clear();
    clearActiveCompanyId();
    const next = pathname && pathname !== "/login" ? `?next=${encodeURIComponent(pathname)}` : "";
    router.replace(`/login${next}`);
  }, [pathname, queryClient, router]);

  React.useEffect(() => {
    setSessionExpiredHandler(toLogin);
    return () => setSessionExpiredHandler(null);
  }, [toLogin]);

  const query = useQuery<Me, ApiError>({
    queryKey: ["me", companyId ?? "none"],
    queryFn: authApi.me,
    enabled: companyId !== undefined,
    retry: false,
  });

  const me = query.data ?? null;

  // Choix de l'entreprise : celle mémorisée si elle est toujours accessible, sinon la première.
  React.useEffect(() => {
    if (!me || companyId === undefined) return;
    const first = me.companies[0];
    if (!first) return;
    if (!companyId || !me.companies.some((c) => c.id === companyId)) {
      setActiveCompanyId(first.id);
      setCompanyId(first.id);
    }
  }, [me, companyId]);

  // Accès à l'entreprise mémorisée révoqué : on l'oublie et on rechoisit.
  React.useEffect(() => {
    if (query.error?.code === "tenant.forbidden") {
      clearActiveCompanyId();
      setCompanyId(null);
    }
  }, [query.error]);

  const switchCompany = React.useCallback(
    (id: string) => {
      setActiveCompanyId(id);
      queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
      setCompanyId(id);
      router.refresh();
    },
    [queryClient, router],
  );

  const logout = React.useCallback(async () => {
    try {
      await authApi.logout();
    } finally {
      toLogin();
    }
  }, [toLogin]);

  const company = me?.companies.find((c) => c.id === companyId) ?? null;
  const permissions = company && me ? me.permissions : EMPTY;

  let status: SessionStatus = "loading";
  if (query.isError && query.error.code !== "tenant.forbidden") status = "error";
  else if (me) status = me.companies.length === 0 ? "no-company" : company ? "authenticated" : "loading";

  const value = React.useMemo<SessionValue>(
    () => ({
      status,
      me,
      company,
      permissions,
      error: query.error ?? null,
      can: (code) => canPermission(permissions, code),
      switchCompany,
      logout,
      refetch: () => void query.refetch(),
    }),
    [status, me, company, permissions, query, switchCompany, logout],
  );

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}
