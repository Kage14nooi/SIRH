/** Codes de permission `module.ressource.action`.
 *
 *  ATTENTION : le frontend ne DÉCIDE rien. Ces codes servent uniquement à masquer ce qui est
 *  inutile (confort). Le backend refuse toute action non autorisée, quel que soit ce que l'UI affiche.
 *  Source de vérité : backend `apps/accounts/permissions.py` (catalogue consolidé). */
export const PERM = {
  companyRead: "tenants.company.read",
  establishmentRead: "tenants.establishment.read",
  establishmentCreate: "tenants.establishment.create",
  rolesRead: "accounts.role.read",
  rolesManage: "accounts.role.manage",
  membershipsRead: "accounts.membership.read",
  membershipsManage: "accounts.membership.manage",
  auditRead: "audit.log.read",
  departmentRead: "organization.department.read",
  departmentManage: "organization.department.manage",
  positionRead: "organization.position.read",
  positionManage: "organization.position.manage",
  employeeRead: "employees.employee.read",
  employeeManage: "employees.employee.manage",
  contractRead: "contracts.contract.read",
  contractManage: "contracts.contract.manage",
  contractApprove: "contracts.contract.approve",
  salaryManage: "contracts.salary.manage",
  contractTypeRead: "contracts.type.read",
  contractTypeManage: "contracts.type.manage",
  salaryRead: "contracts.salary.read",
  sensitiveRead: "employees.sensitive.read",
  sensitiveManage: "employees.sensitive.manage",
  leaveTypeRead: "leaves.type.read",
  leaveTypeManage: "leaves.type.manage",
  leaveRequestCreate: "leaves.request.create",
  leaveRequestRead: "leaves.request.read",
  leaveBalanceRead: "leaves.balance.read",
  leaveBalanceManage: "leaves.balance.manage",
  workflowDefinitionRead: "workflows.definition.read",
  workflowDefinitionManage: "workflows.definition.manage",
  workflowInstanceRead: "workflows.instance.read",
  workflowTaskAct: "workflows.task.act",
  notificationsInbox: "notifications.inbox.use",
} as const;

/** Permissions des modules métier PLANIFIÉS : codes proposés selon la convention, à confirmer
 *  quand chaque module backend existera (phases 2 à 6). Aucun utilisateur ne les possède encore. */
export const PLANNED_PERM = {
  employees: "employees.employee.read", // livré (phase 2)
  contracts: "contracts.contract.read",
  attendance: "attendance.event.read",
  payroll: "payroll.run.read",
} as const;

export function can(permissions: readonly string[], code: string | undefined): boolean {
  return code === undefined || permissions.includes(code);
}

export function canAny(permissions: readonly string[], codes: readonly string[]): boolean {
  return codes.some((code) => permissions.includes(code));
}
