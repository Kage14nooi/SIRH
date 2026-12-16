import { useTranslations } from "next-intl";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import type { LeaveStatus } from "@/types/domain";

const VARIANT: Record<LeaveStatus, NonNullable<BadgeProps["variant"]>> = {
  pending: "info",
  approved: "success",
  rejected: "destructive",
  cancelled: "neutral",
};

export function LeaveStatusBadge({ status }: { status: LeaveStatus }) {
  const t = useTranslations("leaves");
  return <Badge variant={VARIANT[status]}>{t(`statuses.${status}`)}</Badge>;
}

export const LEAVE_STATUSES: LeaveStatus[] = ["pending", "approved", "rejected", "cancelled"];
