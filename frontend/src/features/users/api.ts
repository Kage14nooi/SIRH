import { api } from "@/lib/api/client";
import type { Membership, MembershipStatus, Paginated, PermissionInfo, Role, ScopeType } from "@/types/domain";

export interface MembershipQuery {
  page: number;
  page_size: number;
  ordering?: string;
  status?: string;
}

export const membershipsApi = {
  list: (query: MembershipQuery) => api<Paginated<Membership>>("/memberships/", { query: { ...query } }),
  invite: (input: { email: string; role_id: number; scope_type: ScopeType }) =>
    api<Membership>("/memberships/", { method: "POST", body: input }),
  update: (id: number, patch: { status?: Exclude<MembershipStatus, "invited">; role_id?: number }) =>
    api<Membership>(`/memberships/${id}/`, { method: "PATCH", body: patch }),
};

export const rolesApi = {
  list: () => api<Role[]>("/roles/"),
  create: (input: { name: string; permissions: string[] }) => api<Role>("/roles/", { method: "POST", body: input }),
  update: (id: number, patch: { name?: string; permissions?: string[] }) =>
    api<Role>(`/roles/${id}/`, { method: "PATCH", body: patch }),
  remove: (id: number) => api<void>(`/roles/${id}/`, { method: "DELETE" }),
  permissions: () => api<PermissionInfo[]>("/permissions/"),
};
