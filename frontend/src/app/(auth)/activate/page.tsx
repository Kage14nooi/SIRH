import { Suspense } from "react";
import { SetPasswordForm } from "@/features/auth/components/set-password-form";

export default function ActivatePage() {
  return (
    <Suspense>
      <SetPasswordForm mode="activate" />
    </Suspense>
  );
}
