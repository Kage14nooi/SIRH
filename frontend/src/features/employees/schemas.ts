import { z } from "zod";

export const employeeSchema = z.object({
  matricule: z.string().trim().min(1, "required").max(30, "tooLong"),
  first_name: z.string().trim().min(1, "required").max(100, "tooLong"),
  last_name: z.string().trim().min(1, "required").max(100, "tooLong"),
  work_email: z.string().trim().max(254, "tooLong").email("emailInvalid").or(z.literal("")),
});
export type EmployeeFormValues = z.input<typeof employeeSchema>;
export type EmployeeValues = z.output<typeof employeeSchema>;

export const dateActionSchema = z.object({
  date: z.string().min(1, "required"),
  reason: z.string().trim().max(255, "tooLong").optional(),
});
export type DateActionValues = z.output<typeof dateActionSchema>;
