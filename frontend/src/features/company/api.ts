import { api } from "@/lib/api/client";
import type { Establishment, EstablishmentInput, Paginated } from "@/types/domain";

export interface EstablishmentQuery {
  page: number;
  page_size: number;
  ordering?: string;
  search?: string;
  status?: string;
}

export const establishmentsApi = {
  list: (query: EstablishmentQuery) => api<Paginated<Establishment>>("/establishments/", { query: { ...query } }),
  create: (input: EstablishmentInput) => api<Establishment>("/establishments/", { method: "POST", body: input }),
};
