/** Conformité du contrat d'API : ce fichier ne s'exécute pas, il est vérifié par `tsc` (npm run typecheck).
 *  Si le backend change un champ, la régénération (`npm run api:types`) fait échouer la compilation ici. */
import type { components } from "./api.generated";
import type { AuditEntry, Company, Establishment, Me, Membership, PermissionInfo, Role, SessionInfo } from "./domain";

type S = components["schemas"];

// Réponse du backend -> type utilisé par l'application : doit être assignable.
export const company = (x: S["Company"]): Company => x;
export const me = (x: S["Me"]): Me => x;
export const establishment = (x: S["Establishment"]): Establishment => x;
export const role = (x: S["Role"]): Role => x;
export const permission = (x: S["Permission"]): PermissionInfo => x;
export const audit = (x: S["AuditLog"]): AuditEntry => x;
export const membership = (x: S["Membership"]): Membership => x;
export const session = (x: S["Session"]): SessionInfo => x;

// Phase 3 : congés, workflows, notifications.
import type {
  AppNotification, LeaveBalance, LeaveRequest, LeaveType, WorkflowDefinition, WorkflowDelegation, WorkflowInstance, WorkflowTask,
} from "./domain";

export const leaveType = (x: S["LeaveType"]): LeaveType => x;
export const leaveRequest = (x: S["LeaveRequest"]): LeaveRequest => x;
export const leaveBalance = (x: S["Balance"]): LeaveBalance => x;
export const workflowInstance = (x: S["Instance"]): WorkflowInstance => x;
export const workflowTask = (x: S["Task"]): WorkflowTask => x;
export const workflowDefinition = (x: S["Definition"]): WorkflowDefinition => x;
export const workflowDelegation = (x: S["Delegation"]): WorkflowDelegation => x;
export const notification = (x: S["Notification"]): AppNotification => x;
