"use client";

import { useTranslations } from "next-intl";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useSession } from "@/features/auth/session";

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5 sm:flex-row sm:gap-4">
      <dt className="text-sm text-muted-foreground sm:w-48 sm:shrink-0">{label}</dt>
      <dd className="text-sm font-medium">{value || "—"}</dd>
    </div>
  );
}

/** Données issues de /me (liste des entreprises accessibles) : pas d'appel supplémentaire. */
export function CompanyCard() {
  const t = useTranslations("company");
  const { company } = useSession();
  if (!company) return null;
  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between space-y-0">
        <CardTitle>{company.name}</CardTitle>
        <Badge variant={company.status === "active" ? "success" : "warning"}>{t(`status.${company.status}`)}</Badge>
      </CardHeader>
      <CardContent>
        <dl className="space-y-3">
          <Row label={t("legalName")} value={company.legal_name} />
          <Row label={t("registration")} value={company.registration_number} />
          <Row label={t("country")} value={company.country_code} />
          <Row label={t("currency")} value={company.payroll_currency_code} />
          <Row label={t("language")} value={company.default_language_code} />
          <Row label={t("timezone")} value={company.timezone} />
        </dl>
      </CardContent>
    </Card>
  );
}
