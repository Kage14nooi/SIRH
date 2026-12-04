import type fr from "../messages/fr.json";

/** Clés de traduction typées : une clé inexistante échoue à la compilation (tsc). */
declare global {
  // Fusion de déclaration exigée par next-intl v3 (interface globale `IntlMessages`).
  // eslint-disable-next-line @typescript-eslint/no-empty-object-type
  interface IntlMessages extends Messages {}
}
type Messages = typeof fr;
export {};
