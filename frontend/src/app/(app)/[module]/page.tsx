"use client";

import { Construction } from "lucide-react";
import { useTranslations } from "next-intl";
import { notFound } from "next/navigation";
import { use } from "react";
import { PageHeader } from "@/components/layout/page-header";
import { RequirePermission } from "@/components/layout/forbidden";
import { Alert } from "@/components/ui/alert";
import { NAV_ITEMS, PLANNED_SLUGS } from "@/lib/navigation";

/** Modules métier planifiés (employés, contrats, congés, présences, paie, workflows).
 *  Aucun endpoint backend n'existe encore : cette page est un emplacement, pas une fonctionnalité.
 *  Elle sera remplacée module par module quand les phases 2 à 6 du backend seront livrées. */
export default function PlannedModulePage({ params }: { params: Promise<{ module: string }> }) {
  const { module } = use(params);
  const t = useTranslations("nav");
  const tp = useTranslations("planned");
  if (!PLANNED_SLUGS.includes(module)) notFound();
  const item = NAV_ITEMS.find((i) => i.href === `/${module}`);
  if (!item) notFound();

  return (
    <RequirePermission code={item.permission ?? ""}>
      <PageHeader title={t(`items.${item.key}`)} />
      <Alert variant="info" title={tp("title")}>
        <p className="flex items-center gap-2">
          <Construction className="size-4" aria-hidden />
          {tp("body", { phase: item.phase ?? 0 })}
        </p>
      </Alert>
    </RequirePermission>
  );
}
