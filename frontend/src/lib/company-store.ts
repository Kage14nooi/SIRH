/** Entreprise active. Simple préférence d'interface (UUID public, pas un secret) :
 *  le backend revérifie l'accès à CHAQUE requête via l'en-tête X-Company-Id. */
const COOKIE = "active_company";
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  for (const part of document.cookie.split("; ")) {
    const [key, ...rest] = part.split("=");
    if (key === name) return decodeURIComponent(rest.join("="));
  }
  return null;
}

export function getActiveCompanyId(): string | null {
  const value = readCookie(COOKIE);
  return value && UUID.test(value) ? value : null;
}

export function setActiveCompanyId(id: string): void {
  if (!UUID.test(id)) return;
  document.cookie = `${COOKIE}=${encodeURIComponent(id)}; path=/; max-age=31536000; SameSite=Lax`;
}

export function clearActiveCompanyId(): void {
  document.cookie = `${COOKIE}=; path=/; max-age=0; SameSite=Lax`;
}
