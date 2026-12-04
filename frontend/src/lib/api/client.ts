import { getActiveCompanyId, readCookie } from "@/lib/company-store";
import { ApiError, parseErrorBody } from "./errors";

/** Client HTTP unique. Sécurité de session :
 *  - aucun jeton dans le JavaScript : la session est un cookie HttpOnly posé par Django ;
 *  - CSRF : en-tête X-CSRFToken (double soumission) sur toute méthode non sûre ;
 *  - tenant : X-Company-Id, revérifié par le backend à chaque requête. */
const BASE = "/api/v1";
const UNSAFE = new Set(["POST", "PUT", "PATCH", "DELETE"]);

type Query = Record<string, string | number | boolean | null | undefined>;

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  query?: Query;
  signal?: AbortSignal;
  /** Désactive l'en-tête d'entreprise (appels avant le choix de l'entreprise). */
  noCompany?: boolean;
}

let onSessionExpired: (() => void) | null = null;
export function setSessionExpiredHandler(handler: (() => void) | null): void {
  onSessionExpired = handler;
}

export function buildUrl(path: string, query?: Query): string {
  const url = `${BASE}${path}`;
  if (!query) return url;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== "") params.set(key, String(value));
  }
  const qs = params.toString();
  return qs ? `${url}?${qs}` : url;
}

async function ensureCsrfCookie(): Promise<string | null> {
  const existing = readCookie("csrftoken");
  if (existing) return existing;
  await fetch(`${BASE}/auth/csrf/`, { credentials: "same-origin", cache: "no-store" });
  return readCookie("csrftoken");
}

export async function api<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = options.method ?? "GET";
  const headers: Record<string, string> = { Accept: "application/json" };

  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (UNSAFE.has(method)) {
    const token = await ensureCsrfCookie();
    if (token) headers["X-CSRFToken"] = token;
  }
  if (!options.noCompany) {
    const company = getActiveCompanyId();
    if (company) headers["X-Company-Id"] = company;
  }

  let response: Response;
  try {
    response = await fetch(buildUrl(path, options.query), {
      method,
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      credentials: "same-origin",
      cache: "no-store",
      signal: options.signal,
    });
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === "AbortError") throw cause;
    throw new ApiError(0, "network_error", "Réseau indisponible", null, null);
  }

  if (response.status === 204) return undefined as T;

  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    /* corps vide ou non JSON */
  }

  if (!response.ok) {
    const error = parseErrorBody(response.status, payload);
    if (error.isSessionExpired) onSessionExpired?.();
    throw error;
  }
  return payload as T;
}
