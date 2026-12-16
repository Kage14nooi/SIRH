import { api } from "@/lib/api/client";
import type { Assignment, Employee, EmployeeDetail, EstablishmentRef, Paginated, SensitiveInfo } from "@/types/domain";

export interface EmployeeQuery {
  page: number;
  page_size: number;
  ordering?: string;
  status?: string;
  search?: string;
}

export interface EmployeeInput {
  matricule: string;
  first_name: string;
  last_name: string;
  work_email?: string | null;
}

export const employeesApi = {
  list: (query: EmployeeQuery) => api<Paginated<Employee>>("/employees/", { query: { ...query } }),
  create: (input: EmployeeInput) => api<Employee>("/employees/", { method: "POST", body: input }),
  hire: (id: string, hire_date: string) => api<Employee>(`/employees/${id}/hire/`, { method: "POST", body: { hire_date } }),
  activate: (id: string) => api<Employee>(`/employees/${id}/activate/`, { method: "POST" }),
  suspend: (id: string) => api<Employee>(`/employees/${id}/suspend/`, { method: "POST" }),
  exit: (id: string, exit_date: string, reason: string) =>
    api<Employee>(`/employees/${id}/exit/`, { method: "POST", body: { exit_date, reason } }),
};


export interface AssignInput {
  establishment: string;
  department: string;
  position: string;
  manager?: string | null;
  valid_from: string;
}

export const employeeDetailApi = {
  get: (id: string) => api<EmployeeDetail>(`/employees/${id}/`),
  update: (id: string, patch: Record<string, unknown>) => api<EmployeeDetail>(`/employees/${id}/`, { method: "PATCH", body: patch }),
  assignments: (id: string) => api<Assignment[]>(`/employees/${id}/assignments/`),
  assign: (id: string, input: AssignInput) => api<Assignment>(`/employees/${id}/assignments/`, { method: "POST", body: input }),
  sensitive: (id: string) => api<SensitiveInfo>(`/employees/${id}/sensitive/`),
  setSensitive: (id: string, input: { national_id?: string | null; iban?: string | null }) =>
    api<SensitiveInfo>(`/employees/${id}/sensitive/`, { method: "PUT", body: input }),
  establishments: () => api<Paginated<EstablishmentRef>>("/establishments/", { query: { page_size: 100 } }),
  managers: () => api<Paginated<Employee>>("/employees/", { query: { page_size: 100, ordering: "last_name" } }),
};
