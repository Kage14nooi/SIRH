import type { AppNotification } from "@/types/domain";

/** Types d'événements affichables. Un type inconnu (module plus récent que l'interface) reste lisible grâce au texte générique. */
export const KNOWN_KINDS = [
  "workflow_task.assigned", "workflow_task.reminder", "workflow_task.escalated", "workflow.approved", "workflow.rejected",
  "workflow_delegation.created", "workflow_delegation.revoked",
] as const;
export type KnownKind = (typeof KNOWN_KINDS)[number];
export type KindKey =
  | "workflow_task_assigned" | "workflow_task_reminder" | "workflow_task_escalated" | "workflow_approved" | "workflow_rejected"
  | "workflow_delegation_created" | "workflow_delegation_revoked";

export function isKnownKind(kind: string): kind is KnownKind {
  return (KNOWN_KINDS as readonly string[]).includes(kind);
}

/** Clé i18n d'un type d'événement (les points deviennent des soulignés). */
export function kindKey(kind: KnownKind): KindKey {
  return kind.replace(".", "_") as KindKey;
}

/** Page où traiter la notification : tâche à décider -> approbations ; issue d'une demande de congé -> congés. */
export function targetHref(n: AppNotification): string {
  if (n.kind === "workflow.approved" || n.kind === "workflow.rejected") return n.params.code === "leave.request" ? "/leaves" : "/workflows";
  return "/workflows";
}
