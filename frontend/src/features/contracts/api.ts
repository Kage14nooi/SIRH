import { api } from "@/lib/api/client";
import type {
  Amendment, Contract, ContractType, ContractTypeRule, ContractTypeWithRules, Employee, EstablishmentRef, Paginated, SalaryLine,
} from "@/types/domain";

export interface ContractQuery {
  page: number;
  page_size: number;
  ordering?: string;
  status?: string;
}

export interface ContractInput {
  employee: string;
  establishment: string;
  contract_type: string;
  start_date: string;
  end_date?: string | null;
}

export const contractsApi = {
  list: (query: ContractQuery) => api<Paginated<Contract>>("/contracts/", { query: { ...query } }),
  create: (input: ContractInput) => api<Contract>("/contracts/", { method: "POST", body: input }),
  activate: (id: string) => api<Contract>(`/contracts/${id}/activate/`, { method: "POST" }),
  suspend: (id: string) => api<Contract>(`/contracts/${id}/suspend/`, { method: "POST" }),
  resume: (id: string) => api<Contract>(`/contracts/${id}/resume/`, { method: "POST" }),
  terminate: (id: string, termination_date: string, reason: string) =>
    api<Contract>(`/contracts/${id}/terminate/`, { method: "POST", body: { termination_date, reason } }),
  setSalary: (id: string, input: { base_amount: string; period_unit: string; valid_from: string }) =>
    api<unknown>(`/contracts/${id}/salaries/`, { method: "POST", body: input }),
  types: () => api<Paginated<ContractType>>("/contract-types/", { query: { page_size: 100 } }),
  employees: () => api<Paginated<Employee>>("/employees/", { query: { page_size: 100, ordering: "last_name" } }),
  establishments: () => api<Paginated<EstablishmentRef>>("/establishments/", { query: { page_size: 100 } }),
};


export const contractDetailApi = {
  get: (id: string) => api<Contract>(`/contracts/${id}/`),
  salaries: (id: string) => api<SalaryLine[]>(`/contracts/${id}/salaries/`),
  addSalary: (id: string, input: { base_amount: string; period_unit: string; valid_from: string; reason?: string }) =>
    api<SalaryLine>(`/contracts/${id}/salaries/`, { method: "POST", body: input }),
  amendments: (id: string) => api<Amendment[]>(`/contracts/${id}/amendments/`),
  extend: (id: string, new_end_date: string, reason: string) =>
    api<Contract>(`/contracts/${id}/extend/`, { method: "POST", body: { new_end_date, reason } }),
  cancel: (id: string, reason: string) => api<Contract>(`/contracts/${id}/cancel/`, { method: "POST", body: { reason } }),
};

export const contractTypesApi = {
  list: () => api<Paginated<ContractTypeWithRules>>("/contract-types/", { query: { page_size: 100 } }),
  create: (input: { code: string; label: string; is_fixed_term: boolean }) => api<ContractType>("/contract-types/", { method: "POST", body: input }),
  setActive: (id: string, is_active: boolean) => api<ContractType>(`/contract-types/${id}/`, { method: "PATCH", body: { is_active } }),
  setRule: (id: string, rule: ContractTypeRule) => api<ContractTypeRule>(`/contract-types/${id}/rules/`, { method: "PUT", body: rule }),
  removeRule: (id: string, kind: string) => api<void>(`/contract-types/${id}/rules/`, { method: "DELETE", query: { kind } }),
};
