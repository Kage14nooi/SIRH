import { z } from "zod";

export const inviteSchema = z.object({
  email: z.string().trim().min(1, "required").email("emailInvalid").max(254, "tooLong"),
  role_id: z.coerce.number({ invalid_type_error: "required" }).int().positive("required"),
  scope_type: z.enum(["company", "subordinates", "self"]),
});
export type InviteFormValues = z.input<typeof inviteSchema>;
export type InviteValues = z.output<typeof inviteSchema>;
