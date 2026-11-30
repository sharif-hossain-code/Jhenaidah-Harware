import type { Metadata } from "next";

import { LoginForm } from "./login-form";

export const metadata: Metadata = { title: "Sign in" };

export default function LoginPage() {
  return (
    <main className="flex flex-1 items-center justify-center px-4 py-12">
      <div className="w-full max-w-sm">
        <p className="text-sm font-semibold uppercase tracking-wide text-gold">Jhenaidah</p>
        <h1 className="mt-1 text-2xl font-bold text-navy">Sign in</h1>
        <p className="mt-1 text-sm text-muted">Staff access to the ERP and POS.</p>
        <div className="mt-6 rounded-lg bg-surface p-6 shadow-sm">
          <LoginForm />
        </div>
      </div>
    </main>
  );
}
