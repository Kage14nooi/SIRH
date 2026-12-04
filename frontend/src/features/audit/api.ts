import { api } from "@/lib/api/client";
import type { AuditEntry, Paginated } from "@/types/domain";

export interface AuditQuery {
  page: number;
  page_size: number;
  action?: string;
  object_type?: string;
  date_from?: string;
  date_to?: string;
}

export const auditApi = {
  list: (query: AuditQuery) => api<Paginated<AuditEntry>>("/audit/", { query: { ...query } }),
};
