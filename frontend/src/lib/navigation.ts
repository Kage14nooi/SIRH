import {
  Building2,
  CalendarDays,
  Clock,
  FileText,
  GitBranch,
  History,
  LayoutDashboard,
  Network,
  Settings,
  ShieldCheck,
  UserCog,
  Users,
  Wallet,
  type LucideIcon,
} from "lucide-react";
import { can, PERM, PLANNED_PERM } from "./permissions";

export type NavGroupKey = "general" | "organization" | "hr" | "administration";

export type NavKey =
  | "dashboard" | "company" | "organization" | "employees" | "contracts" | "leaves" | "attendance"
  | "payroll" | "workflows" | "users" | "roles" | "audit" | "settings";

export interface NavItem {
  key: NavKey; // clé i18n : nav.items.<key>
  href: string;
  icon: LucideIcon;
  group: NavGroupKey;
  /** Permission requise pour VOIR l'entrée (undefined = tout utilisateur connecté). */
  permission?: string;
  /** `planned` : page d'attente tant que le module backend n'existe pas (phase indiquée). */
  status: "available" | "planned";
  phase?: number;
}

/** Registre unique de navigation. Ajouter un module = ajouter une ligne ici. */
export const NAV_ITEMS: readonly NavItem[] = [
  { key: "dashboard", href: "/dashboard", icon: LayoutDashboard, group: "general", status: "available" },

  { key: "company", href: "/company", icon: Building2, group: "organization", permission: PERM.companyRead, status: "available" },
  { key: "organization", href: "/organization", icon: Network, group: "organization", permission: PERM.departmentRead, status: "available" },

  { key: "employees", href: "/employees", icon: Users, group: "hr", permission: PERM.employeeRead, status: "available" },
  { key: "contracts", href: "/contracts", icon: FileText, group: "hr", permission: PERM.contractRead, status: "available" },
  { key: "leaves", href: "/leaves", icon: CalendarDays, group: "hr", permission: PERM.leaveRequestCreate, status: "available" },
  { key: "attendance", href: "/attendance", icon: Clock, group: "hr", permission: PLANNED_PERM.attendance, status: "planned", phase: 4 },
  { key: "payroll", href: "/payroll", icon: Wallet, group: "hr", permission: PLANNED_PERM.payroll, status: "planned", phase: 5 },
  { key: "workflows", href: "/workflows", icon: GitBranch, group: "hr", permission: PERM.workflowTaskAct, status: "available" },

  { key: "users", href: "/users", icon: UserCog, group: "administration", permission: PERM.membershipsRead, status: "available" },
  { key: "roles", href: "/roles", icon: ShieldCheck, group: "administration", permission: PERM.rolesRead, status: "available" },
  { key: "audit", href: "/audit", icon: History, group: "administration", permission: PERM.auditRead, status: "available" },
  { key: "settings", href: "/settings", icon: Settings, group: "administration", status: "available" },
];

export const GROUP_ORDER: readonly NavGroupKey[] = ["general", "organization", "hr", "administration"];

export interface NavGroup {
  key: NavGroupKey;
  items: NavItem[];
}

/** Entrées visibles pour ces permissions, regroupées dans l'ordre d'affichage. */
export function visibleNav(permissions: readonly string[]): NavGroup[] {
  return GROUP_ORDER.map((key) => ({
    key,
    items: NAV_ITEMS.filter((item) => item.group === key && can(permissions, item.permission)),
  })).filter((group) => group.items.length > 0);
}

export function findNavItem(pathname: string): NavItem | undefined {
  return NAV_ITEMS.find((item) => pathname === item.href || pathname.startsWith(`${item.href}/`));
}

export const PLANNED_SLUGS: readonly string[] = NAV_ITEMS.filter((i) => i.status === "planned").map((i) =>
  i.href.slice(1),
);
