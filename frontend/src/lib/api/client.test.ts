import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { clearActiveCompanyId, setActiveCompanyId } from "@/lib/company-store";
import { api, buildUrl, setSessionExpiredHandler } from "./client";
import { ApiError, fieldErrors } from "./errors";

const COMPANY = "3f6c2a1e-8b4d-4e2a-9c1f-5d7e8a9b0c12";

function mockFetch(responses: Array<{ status: number; body?: unknown }>) {
  const calls: Array<{ url: string; init: RequestInit }> = [];
  const queue = [...responses];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit) => {
      calls.push({ url, init });
      const r = queue.shift() ?? { status: 200, body: {} };
      return new Response(r.status === 204 ? null : JSON.stringify(r.body ?? {}), { status: r.status });
    }),
  );
  return calls;
}

beforeEach(() => {
  document.cookie = "csrftoken=; max-age=0; path=/";
  clearActiveCompanyId();
});
afterEach(() => {
  vi.unstubAllGlobals();
  setSessionExpiredHandler(null);
});

describe("buildUrl", () => {
  it("ignore les paramètres vides", () => {
    expect(buildUrl("/x/", { a: 1, b: "", c: undefined, d: null, e: "z" })).toBe("/api/v1/x/?a=1&e=z");
  });
});

describe("api client", () => {
  it("n'envoie ni jeton ni identifiant d'entreprise inventé sur un GET", async () => {
    const calls = mockFetch([{ status: 200, body: { ok: 1 } }]);
    await api("/me/");
    const headers = calls[0]!.init.headers as Record<string, string>;
    expect(headers["X-CSRFToken"]).toBeUndefined();
    expect(headers["X-Company-Id"]).toBeUndefined();
    expect(calls[0]!.init.credentials).toBe("same-origin");
  });

  it("ajoute X-Company-Id quand une entreprise est active", async () => {
    setActiveCompanyId(COMPANY);
    const calls = mockFetch([{ status: 200 }]);
    await api("/establishments/");
    expect((calls[0]!.init.headers as Record<string, string>)["X-Company-Id"]).toBe(COMPANY);
  });

  it("refuse d'envoyer un cookie d'entreprise qui n'est pas un UUID", async () => {
    document.cookie = "active_company=pas-un-uuid; path=/";
    const calls = mockFetch([{ status: 200 }]);
    await api("/me/");
    expect((calls[0]!.init.headers as Record<string, string>)["X-Company-Id"]).toBeUndefined();
  });

  it("récupère le cookie CSRF puis l'envoie sur un POST", async () => {
    const calls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init: RequestInit) => {
        calls.push(`${init.method ?? "GET"} ${url}`);
        if (url.endsWith("/auth/csrf/")) document.cookie = "csrftoken=tok123; path=/";
        else expect((init.headers as Record<string, string>)["X-CSRFToken"]).toBe("tok123");
        return new Response("{}", { status: 200 });
      }),
    );
    await api("/auth/logout/", { method: "POST" });
    expect(calls).toEqual(["GET /api/v1/auth/csrf/", "POST /api/v1/auth/logout/"]);
  });

  it("ne demande pas X-Company-Id quand noCompany est vrai", async () => {
    setActiveCompanyId(COMPANY);
    const calls = mockFetch([{ status: 200 }, { status: 200 }]);
    document.cookie = "csrftoken=t; path=/";
    await api("/auth/login/", { method: "POST", body: {}, noCompany: true });
    expect((calls[0]!.init.headers as Record<string, string>)["X-Company-Id"]).toBeUndefined();
  });

  it("transforme une erreur API en ApiError typée", async () => {
    mockFetch([{ status: 400, body: { code: "validation.error", message: "x", details: { email: ["Invalide"] }, request_id: "r1" } }]);
    const error = await api("/x/").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).requestId).toBe("r1");
    expect(fieldErrors(error)).toEqual({ email: ["Invalide"] });
  });

  it("signale l'expiration de session", async () => {
    const handler = vi.fn();
    setSessionExpiredHandler(handler);
    mockFetch([{ status: 403, body: { code: "not_authenticated", message: "", details: null, request_id: null } }]);
    await expect(api("/me/")).rejects.toBeInstanceOf(ApiError);
    expect(handler).toHaveBeenCalledOnce();
  });

  it("ne déclenche pas l'expiration pour un refus de permission", async () => {
    const handler = vi.fn();
    setSessionExpiredHandler(handler);
    mockFetch([{ status: 403, body: { code: "permission_denied", message: "", details: null, request_id: null } }]);
    await expect(api("/roles/")).rejects.toBeInstanceOf(ApiError);
    expect(handler).not.toHaveBeenCalled();
  });

  it("gère 204 et les pannes réseau", async () => {
    document.cookie = "csrftoken=t; path=/";
    mockFetch([{ status: 204 }]);
    expect(await api("/auth/logout/", { method: "POST" })).toBeUndefined();
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("offline"))));
    await expect(api("/me/")).rejects.toMatchObject({ code: "network_error", status: 0 });
  });
});
