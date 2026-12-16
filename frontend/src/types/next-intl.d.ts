import type fr from "../messages/fr.json";
import type notifications from "../messages/modules/notifications.fr.json";
import type workflows from "../messages/modules/workflows.fr.json";
import type leaves from "../messages/modules/leaves.fr.json";
import type recruitment from "../messages/modules/recruitment.fr.json";
import type training from "../messages/modules/training.fr.json";
import type reporting from "../messages/modules/reporting.fr.json";
import type attendance from "../messages/modules/attendance.fr.json";
import type payroll from "../messages/modules/payroll.fr.json";

/** Clés de traduction typées : une clé inexistante échoue à la compilation (tsc). */
declare global {
  // Fusion de déclaration exigée par next-intl v3 (interface globale `IntlMessages`).
  // eslint-disable-next-line @typescript-eslint/no-empty-object-type
  interface IntlMessages extends Messages {}
}
type Messages = typeof fr & typeof notifications & typeof workflows & typeof leaves & typeof recruitment &
  typeof training & typeof reporting & typeof attendance & typeof payroll;
export {};
