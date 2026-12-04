import { z } from "zod";

const optionalText = (max: number) => z.string().trim().max(max, "tooLong");

/** Ergonomie seulement : le backend valide (unicité du code par entreprise, etc.). */
export const establishmentSchema = z.object({
  code: z.string().trim().min(1, "required").max(30, "tooLong"),
  name: z.string().trim().min(1, "required").max(150, "tooLong"),
  city: optionalText(100),
  address: optionalText(255),
  country_code: z.string().trim().regex(/^([A-Za-z]{2})?$/, "countryCode"),
  timezone: optionalText(64),
});
export type EstablishmentFormValues = z.infer<typeof establishmentSchema>;

/** Chaîne vide → null : le backend interprète NULL comme « hérité de l'entreprise ». */
export function toEstablishmentInput(v: EstablishmentFormValues) {
  const orNull = (s: string) => (s === "" ? null : s);
  return {
    code: v.code,
    name: v.name,
    city: orNull(v.city),
    address: orNull(v.address),
    country_code: orNull(v.country_code.toUpperCase()),
    timezone: orNull(v.timezone),
  };
}
