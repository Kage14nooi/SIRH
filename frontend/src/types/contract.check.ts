/** Conformité du contrat d'API : ce fichier ne s'exécute pas, il est vérifié par `tsc` (npm run typecheck).
 *  Si le backend change un champ, la régénération (`npm run api:types`) fait échouer la compilation ici. */
import type { components } from "./api.generated";
import type { AuditEntry, Company, Establishment, Me, Membership, PermissionInfo, Role, SessionInfo } from "./domain";

type S = components["schemas"];

// Réponse du backend -> type utilisé par l'application : doit être assignable.
export const company = (x: S["Company"]): Company => x;
export const me = (x: S["Me"]): Me => x;
export const establishment = (x: S["Establishment"]): Establishment => x;
export const role = (x: S["Role"]): Role => x;
export const permission = (x: S["Permission"]): PermissionInfo => x;
export const audit = (x: S["AuditLog"]): AuditEntry => x;
export const membership = (x: S["Membership"]): Membership => x;
export const session = (x: S["Session"]): SessionInfo => x;
