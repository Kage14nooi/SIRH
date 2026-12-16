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
  user_public_id: string;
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

// ---- Phase 2 : organisation, employés, contrats (miroir de l'API ; le backend reste la source de vérité) ----
export type EmployeeStatus = "candidate" | "hired" | "active" | "suspended" | "exited";
export type ContractStatus = "draft" | "in_validation" | "active" | "suspended" | "terminated";

export interface Assignment {
  establishment: { id: string; code: string; name: string };
  department: { id: string; code: string; name: string };
  position: { id: string; code: string; title: string };
  manager: { id: string; matricule: string; name: string } | null;
  valid_from: string;
  valid_to: string | null;
}

export interface Employee {
  id: string;
  matricule: string;
  first_name: string;
  last_name: string;
  work_email: string | null;
  status: EmployeeStatus;
  hire_date: string | null;
  exit_date: string | null;
  assignment: Assignment | null;
}

export interface Department {
  id: string;
  code: string;
  name: string;
  establishment: string | null;
  parent: string | null;
  is_active: boolean;
  version: number;
}

export interface JobPosition {
  id: string;
  code: string;
  title: string;
  is_active: boolean;
  version: number;
}

export interface ContractType {
  id: string;
  code: string;
  label: string;
  is_fixed_term: boolean;
  is_active: boolean;
}

export interface Contract {
  id: string;
  employee: { id: string; matricule: string; name: string };
  establishment: { id: string; code: string; name: string };
  position: { id: string; code: string; title: string } | null;
  contract_type: { id: string; code: string; label: string; is_fixed_term: boolean };
  start_date: string;
  end_date: string | null;
  trial_end_date: string | null;
  working_time_rate: string;
  currency_code: string;
  status: ContractStatus;
  termination_reason: string | null;
  version: number;
}

export interface EstablishmentRef {
  id: string;
  code: string;
  name: string;
}

// ---- Fiches détaillées ----
export interface EmployeeDetail extends Employee {
  birth_date: string | null;
  nationality_country_code: string | null;
  phone: string | null;
  address_line: string | null;
  postal_code: string | null;
  city: string | null;
  country_code: string | null;
  exit_reason: string | null;
  has_account: boolean;
  version: number;
}

export interface MaskedValue {
  set: boolean;
  last4: string | null;
}

export interface SensitiveInfo {
  national_id: MaskedValue;
  iban: MaskedValue;
}

export interface SalaryLine {
  base_amount: string; // décimal en chaîne : jamais de float
  period_unit: "hour" | "day" | "week" | "month" | "year";
  valid_from: string;
  valid_to: string | null;
  change_reason: string | null;
}

export interface Amendment {
  kind: string;
  previous_end_date: string;
  new_end_date: string;
  reason: string;
  created_at: string;
}

export type RuleKind = "max_duration_months" | "max_renewals" | "trial_max_days" | "notice_days";
export type RuleStatus = "draft" | "sourced" | "validated";

export interface ContractTypeRule {
  kind: RuleKind;
  value: number;
  status: RuleStatus;
  source_url: string;
  note: string;
}

export interface ContractTypeWithRules extends ContractType {
  rules: ContractTypeRule[];
}

// ---- Phase 3 : congés, workflows, notifications ----
export type LeaveStatus = "pending" | "approved" | "rejected" | "cancelled";
export type WorkflowInstanceStatus = "in_progress" | "approved" | "rejected" | "cancelled";
export type WorkflowTaskStatus = "pending" | "approved" | "rejected" | "cancelled";

export interface LeaveType {
  id: string;
  code: string;
  label: string;
  is_paid: boolean;
  requires_balance: boolean;
  is_active: boolean;
}

export interface LeaveRequest {
  id: string;
  employee: string;
  employee_matricule: string;
  leave_type: string;
  leave_type_code: string;
  start_date: string;
  end_date: string;
  days: string;
  status: LeaveStatus;
  created_at: string;
}

export interface LeaveBalance {
  employee: string;
  leave_type: string;
  leave_type_code: string;
  balance: string;
  pending: string;
  available: string;
}

export interface WorkflowInstance {
  id: string;
  code: string;
  version: number;
  target_type: string;
  target_id: number;
  status: WorkflowInstanceStatus;
  current_position: number | null;
  created_at: string;
  completed_at: string | null;
}

export interface WorkflowTask {
  /** Résumé lisible de l'objet à décider (fourni par le module métier), jamais de donnée sensible. */
  summary?: Record<string, string> | null;
  escalated: boolean;
  escalated_at: string | null;
  reminded_at: string | null;
  /** Délégant pour qui une décision a été prise (null sinon). */
  on_behalf_of: string | null;
  /** Délégant dont la tâche m'est confiée en ce moment (null sinon). */
  delegated_from: string | null;
  id: string;
  instance: WorkflowInstance;
  step: string;
  status: WorkflowTaskStatus;
  comment: string;
  decided_at: string | null;
  created_at: string;
}

export type ApproverKind = "user" | "role" | "manager";

export interface WorkflowCondition {
  field: string;
  op: "gt" | "gte" | "lt" | "lte" | "eq" | "ne";
  value: unknown;
}

export interface WorkflowStepDef {
  position: number;
  label: string;
  approver_kind: ApproverKind;
  approver_user: string | null;
  approver_role: number | null;
  condition: WorkflowCondition | null;
  remind_after_hours: number | null;
  escalate_after_hours: number | null;
  escalate_role: number | null;
}

export interface WorkflowDefinition {
  id: string;
  code: string;
  version: number;
  label: string;
  is_active: boolean;
  created_at: string;
  steps: WorkflowStepDef[];
}

export interface AppNotification {
  id: string;
  kind: string;
  params: Record<string, unknown>;
  read_at: string | null;
  created_at: string;
}

export interface WorkflowDelegation {
  id: string;
  delegator: string;
  delegator_email: string;
  delegate: string;
  delegate_email: string;
  valid_from: string;
  valid_to: string;
  revoked_at: string | null;
  created_at: string;
  direction: "given" | "received";
  active: boolean;
}
