import { api } from "@/lib/api/client";
import type { Department, JobPosition, Paginated } from "@/types/domain";

export const organizationApi = {
  departments: () => api<Paginated<Department>>("/organization/departments/", { query: { page_size: 100, ordering: "code" } }),
  createDepartment: (input: { code: string; name: string; parent?: string | null }) =>
    api<Department>("/organization/departments/", { method: "POST", body: input }),
  setDepartmentActive: (id: string, is_active: boolean) =>
    api<Department>(`/organization/departments/${id}/`, { method: "PATCH", body: { is_active } }),
  positions: () => api<Paginated<JobPosition>>("/organization/positions/", { query: { page_size: 100, ordering: "code" } }),
  createPosition: (input: { code: string; title: string }) => api<JobPosition>("/organization/positions/", { method: "POST", body: input }),
  setPositionActive: (id: string, is_active: boolean) =>
    api<JobPosition>(`/organization/positions/${id}/`, { method: "PATCH", body: { is_active } }),
};
