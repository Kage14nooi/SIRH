import { z } from "zod";

/** Validation d'ERGONOMIE uniquement (retour immédiat). Le backend valide toujours, et sa politique
 *  de mot de passe (validateurs Django) fait foi. Les messages sont des clés i18n `validation.*`. */
export const PASSWORD_MIN = 12;

const email = z.string().trim().min(1, "required").email("emailInvalid").max(254, "tooLong");
const password = z.string().min(PASSWORD_MIN, "passwordMin");

export const loginSchema = z.object({
  email,
  password: z.string().min(1, "required"),
});
export type LoginValues = z.infer<typeof loginSchema>;

export const codeSchema = z.object({
  code: z
    .string()
    .trim()
    .min(1, "required")
    .max(32, "tooLong"),
});
export type CodeValues = z.infer<typeof codeSchema>;

export const forgotSchema = z.object({ email });
export type ForgotValues = z.infer<typeof forgotSchema>;

export const newPasswordSchema = z
  .object({ password, confirm: z.string().min(1, "required") })
  .refine((v) => v.password === v.confirm, { path: ["confirm"], message: "passwordMismatch" });
export type NewPasswordValues = z.infer<typeof newPasswordSchema>;

export const disableTwoFactorSchema = z.object({
  password: z.string().min(1, "required"),
  code: z.string().trim().min(1, "required").max(32, "tooLong"),
});
export type DisableTwoFactorValues = z.infer<typeof disableTwoFactorSchema>;

export const passwordChangeSchema = z
  .object({
    current_password: z.string().min(1, "required"),
    new_password: password,
    confirm: z.string().min(1, "required"),
  })
  .refine((v) => v.new_password === v.confirm, { path: ["confirm"], message: "passwordMismatch" })
  .refine((v) => v.new_password !== v.current_password, { path: ["new_password"], message: "passwordSame" });
export type PasswordChangeValues = z.infer<typeof passwordChangeSchema>;
