import type { Metadata } from "next";
import { Suspense } from "react";

import { ResetPassword } from "./reset-password";

export const metadata: Metadata = { title: "Reset password" };

export default function ResetPasswordPage() {
  return (
    <main className="flex flex-1 items-center justify-center px-4 py-12">
      <div className="w-full max-w-sm">
        <h1 className="text-2xl font-bold text-navy">Reset password</h1>
        <div className="mt-6 rounded-lg bg-surface p-6 shadow-sm">
          <Suspense>
            <ResetPassword />
          </Suspense>
        </div>
      </div>
    </main>
  );
}
