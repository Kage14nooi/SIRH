/** Types du contrat d'API (miroir des serializers Django). Un test de conformité les compare au
 *  schéma OpenAPI généré (`api.generated.ts`) : toute dérive fait échouer `npm test`. */

export interface Paginated<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface Company {
  id: string;
  name: string;
  legal_name: string | null;
  registration_number: string | null;
  country_code: string;
  payroll_currency_code: string;
  default_language_code: string;
  timezone: string;
  status: "active" | "suspended" | "archived";
}

export interface Me {
  id: string;
  email: string;
  first_name: string;
  last_name: string;
  two_factor_enabled: boolean;
  /** Politique serveur : la 2FA est EXIGÉE pour les permissions sensibles de cet utilisateur et pas encore activée. */
  two_factor_required: boolean;
  companies: Company[];
  permissions: string[];
}

export interface Establishment {
  id: string;
  code: string;
  name: string;
  country_code?: string | null;
  timezone?: string | null;
  address?: string | null;
  city?: string | null;
  status: "active" | "closed";
}

export interface EstablishmentInput {
  code: string;
  name: string;
  country_code?: string | null;
  timezone?: string | null;
  address?: string | null;
  city?: string | null;
}

export interface PermissionInfo {
  code: string;
  module: string;
  description: string;
}

export interface Role {
  id: number;
  name: string;
  is_system: boolean;
  permissions: string[];
}

export type MembershipStatus = "invited" | "active" | "suspended" | "revoked";
export type ScopeType = "company" | "subordinates" | "self";

export interface Membership {
  id: number;
  user_email: string;
  role_id: number;
  role_name: string;
  scope_type: string;
  status: MembershipStatus;
}

export interface AuditEntry {
  id: number;
  occurred_at: string;
  user_id: number | null;
  action: string;
  object_type: string;
  object_id: number | null;
  changes: unknown;
  ip_address: string | null;
  request_id: string | null;
}

export interface SessionInfo {
  id: string;
  ip_address: string | null;
  user_agent: string;
  created_at: string;
  last_seen_at: string;
  current: boolean;
}
