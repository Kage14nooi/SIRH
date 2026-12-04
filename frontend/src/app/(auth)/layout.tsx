import { getTranslations } from "next-intl/server";
import { LocaleSwitcher } from "@/components/locale-switcher";
import { ThemeToggle } from "@/components/theme";
import { Card, CardContent } from "@/components/ui/card";

export default async function AuthLayout({ children }: { children: React.ReactNode }) {
  const t = await getTranslations("auth");
  return (
    <div className="flex min-h-dvh flex-col bg-background lg:grid lg:grid-cols-[1.1fr_1fr]">
      {/* Panneau de marque : masqué sur mobile pour laisser la place au formulaire. */}
      <aside className="relative hidden flex-col justify-between bg-sidebar p-10 text-sidebar-foreground lg:flex">
        <div className="flex items-center gap-2.5">
          <span className="flex size-9 items-center justify-center rounded-md bg-primary text-base font-bold text-primary-foreground">S</span>
          <span className="text-lg font-semibold tracking-tight">SIRH</span>
        </div>
        <div className="max-w-md space-y-3">
          <p className="text-3xl font-semibold leading-tight tracking-tight">{t("brand.headline")}</p>
          <p className="text-sidebar-muted">{t("brand.body")}</p>
        </div>
        <p className="text-xs text-sidebar-muted">{t("brand.footer")}</p>
      </aside>
      <div className="flex flex-1 flex-col">
        <div className="flex items-center justify-end gap-2 p-4">
          <LocaleSwitcher id="auth-locale" />
          <ThemeToggle />
        </div>
        <main className="flex flex-1 items-center justify-center px-4 pb-12">
          <Card className="w-full max-w-md">
            <CardContent className="p-6 pt-6 sm:p-8">{children}</CardContent>
          </Card>
        </main>
      </div>
    </div>
  );
}
