import { api } from "@/lib/api/client";
import type { Employee, LeaveBalance, LeaveRequest, LeaveType, Paginated } from "@/types/domain";

export interface RequestQuery {
  page: number;
  page_size: number;
  ordering?: string;
  status?: string;
}

export interface LeaveRequestInput {
  leave_type: string;
  start_date: string;
  end_date: string;
  days: string;
  reason?: string;
}

export interface BalanceAdjustInput {
  employee: string;
  leave_type: string;
  days: string;
  reason: string;
  kind: "credit" | "adjustment";
}

export const leavesApi = {
  types: () => api<Paginated<LeaveType>>("/leave-types/", { query: { page_size: 100 } }),
  createType: (input: { code: string; label: string; is_paid: boolean; requires_balance: boolean }) =>
    api<LeaveType>("/leave-types/", { method: "POST", body: input }),
  setTypeActive: (id: string, is_active: boolean) => api<LeaveType>(`/leave-types/${id}/`, { method: "PATCH", body: { is_active } }),
  // Self-service : mes données, sans lecture à périmètre.
  mine: (status?: string) => api<Paginated<LeaveRequest>>("/leaves/requests/mine/", { query: { page_size: 100, status } }),
  myBalances: () => api<LeaveBalance[]>("/leaves/balances/mine/"),
  create: (input: LeaveRequestInput) => api<LeaveRequest>("/leaves/requests/", { method: "POST", body: input }),
  cancel: (id: string) => api<LeaveRequest>(`/leaves/requests/${id}/cancel/`, { method: "POST" }),
  // Lecture à périmètre (équipe, entreprise…).
  list: (query: RequestQuery) => api<Paginated<LeaveRequest>>("/leaves/requests/", { query: { ...query } }),
  balances: () => api<LeaveBalance[]>("/leaves/balances/"),
  adjust: (input: BalanceAdjustInput) => api<LeaveBalance[]>("/leaves/balances/adjust/", { method: "POST", body: input }),
  employees: () => api<Paginated<Employee>>("/employees/", { query: { page_size: 100, ordering: "last_name" } }),
};
