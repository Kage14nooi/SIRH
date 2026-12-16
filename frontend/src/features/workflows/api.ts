import { api } from "@/lib/api/client";
import type { Membership, Paginated, Role, WorkflowDefinition, WorkflowDelegation, WorkflowInstance, WorkflowTask } from "@/types/domain";

export interface StepInput {
  label?: string;
  approver_kind: "user" | "role" | "manager";
  approver_user?: string;
  approver_role?: number;
  remind_after_hours?: number | null;
  escalate_after_hours?: number | null;
  escalate_role?: number | null;
  condition?: { field: string; op: "gt" | "gte" | "lt" | "lte" | "eq" | "ne"; value: number | string } | null;
}

export const workflowsApi = {
  tasks: (status: string) => api<Paginated<WorkflowTask>>("/workflows/tasks/", { query: { status, page_size: 100 } }),
  approve: (id: string, comment: string) => api<WorkflowInstance>(`/workflows/tasks/${id}/approve/`, { method: "POST", body: { comment } }),
  reject: (id: string, comment: string) => api<WorkflowInstance>(`/workflows/tasks/${id}/reject/`, { method: "POST", body: { comment } }),
  instances: () => api<Paginated<WorkflowInstance>>("/workflows/instances/", { query: { page_size: 100 } }),
  definitions: () => api<Paginated<WorkflowDefinition>>("/workflows/definitions/", { query: { page_size: 100 } }),
  createDefinition: (input: { code: string; label: string; steps: StepInput[] }) =>
    api<WorkflowDefinition>("/workflows/definitions/", { method: "POST", body: input }),
  delegations: () => api<Paginated<WorkflowDelegation>>("/workflows/delegations/", { query: { page_size: 100 } }),
  delegate: (input: { delegate_email: string; valid_from: string; valid_to: string }) =>
    api<WorkflowDelegation>("/workflows/delegations/", { method: "POST", body: input }),
  revokeDelegation: (id: string) => api<WorkflowDelegation>(`/workflows/delegations/${id}/revoke/`, { method: "POST" }),
  roles: () => api<Role[]>("/roles/"),
  members: () => api<Paginated<Membership>>("/memberships/", { query: { page_size: 100, status: "active" } }),
};
