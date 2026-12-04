"use client";

import { useTranslations } from "next-intl";
import { LocaleSwitcher } from "@/components/locale-switcher";
import { PageHeader } from "@/components/layout/page-header";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { useSession } from "@/features/auth/session";
import { PasswordCard } from "@/features/settings/components/password-card";
import { SessionsCard } from "@/features/settings/components/sessions-card";
import { TwoFactorCard } from "@/features/settings/components/two-factor-card";

export default function SettingsPage() {
  const t = useTranslations("settings");
  const { me } = useSession();
  return (
    <>
      <PageHeader title={t("title")} description={t("subtitle")} />
      <div className="grid gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>{t("profile.title")}</CardTitle>
            <CardDescription>{t("profile.description")}</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <dl className="space-y-2 text-sm">
              <div className="flex gap-4">
                <dt className="w-32 shrink-0 text-muted-foreground">{t("profile.email")}</dt>
                <dd className="font-medium">{me?.email}</dd>
              </div>
              <div className="flex gap-4">
                <dt className="w-32 shrink-0 text-muted-foreground">{t("profile.name")}</dt>
                <dd className="font-medium">{`${me?.first_name ?? ""} ${me?.last_name ?? ""}`.trim() || "—"}</dd>
              </div>
            </dl>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>{t("preferences.title")}</CardTitle>
            <CardDescription>{t("preferences.description")}</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2">
            <Label htmlFor="settings-locale">{t("preferences.language")}</Label>
            <div>
              <LocaleSwitcher id="settings-locale" labelled />
            </div>
          </CardContent>
        </Card>
        <div className="xl:col-span-2" id="security">
          <TwoFactorCard />
        </div>
        <PasswordCard />
        <SessionsCard />
      </div>
    </>
  );
}
