import { api } from "@/lib/api/client";
import type { Me, SessionInfo } from "@/types/domain";

export interface LoginResult {
  id?: string;
  email?: string;
  two_factor_required?: boolean;
}

export const authApi = {
  me: () => api<Me>("/me/"),
  login: (email: string, password: string) =>
    api<LoginResult>("/auth/login/", { method: "POST", body: { email, password }, noCompany: true }),
  verifyTwoFactor: (code: string) =>
    api<{ ok: boolean }>("/auth/2fa/verify/", { method: "POST", body: { code }, noCompany: true }),
  logout: () => api<void>("/auth/logout/", { method: "POST" }),
  requestPasswordReset: (email: string) =>
    api<{ ok: boolean }>("/auth/password-reset/", { method: "POST", body: { email }, noCompany: true }),
  confirmPasswordReset: (token: string, password: string) =>
    api<{ ok: boolean }>("/auth/password-reset/confirm/", { method: "POST", body: { token, password }, noCompany: true }),
  activate: (token: string, password: string) =>
    api<{ ok: boolean }>("/auth/activate/", { method: "POST", body: { token, password }, noCompany: true }),
  twoFactorSetup: () =>
    api<{ secret: string; otpauth_uri: string }>("/auth/2fa/setup/", { method: "POST", noCompany: true }),
  twoFactorConfirm: (code: string) =>
    api<{ recovery_codes: string[] }>("/auth/2fa/confirm/", { method: "POST", body: { code }, noCompany: true }),
  changePassword: (current_password: string, new_password: string) =>
    api<{ ok: boolean; revoked_sessions: number }>("/auth/password/change/", {
      method: "POST", body: { current_password, new_password }, noCompany: true,
    }),
  listSessions: () => api<SessionInfo[]>("/auth/sessions/", { noCompany: true }),
  revokeSession: (id: string) => api<void>(`/auth/sessions/${id}/`, { method: "DELETE", noCompany: true }),
  revokeOtherSessions: () =>
    api<{ revoked_sessions: number }>("/auth/sessions/revoke-others/", { method: "POST", noCompany: true }),
  twoFactorDisable: (password: string, code: string) =>
    api<{ ok: boolean }>("/auth/2fa/disable/", { method: "POST", body: { password, code }, noCompany: true }),
};
