/** Format d'erreur unique du backend : { code, message, details, request_id }. */
export interface ApiErrorBody {
  code: string;
  message: string;
  details: unknown;
  request_id: string | null;
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: unknown,
    readonly requestId: string | null,
  ) {
    super(message);
    this.name = "ApiError";
  }

  get isSessionExpired(): boolean {
    return this.code === "not_authenticated";
  }
}

export type FieldErrors = Record<string, string[]>;

/** `details` d'une 400 de validation DRF : { champ: ["message", ...] }. */
export function fieldErrors(error: unknown): FieldErrors | null {
  if (!(error instanceof ApiError) || error.code !== "validation.error") return null;
  const d = error.details;
  if (typeof d !== "object" || d === null || Array.isArray(d)) return null;
  const out: FieldErrors = {};
  for (const [key, value] of Object.entries(d)) {
    if (Array.isArray(value)) out[key] = value.map(String);
  }
  return out;
}

export function parseErrorBody(status: number, body: unknown): ApiError {
  const b = (typeof body === "object" && body !== null ? body : {}) as Partial<ApiErrorBody>;
  return new ApiError(
    status,
    typeof b.code === "string" ? b.code : `http_${status}`,
    typeof b.message === "string" ? b.message : "Erreur",
    b.details ?? null,
    typeof b.request_id === "string" ? b.request_id : null,
  );
}
