"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Button, ErrorNotice, Field, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { useSetMe } from "@/lib/session";
import type { Me } from "@/lib/types";

const schema = z.object({
  username: z.string().trim().min(1, "Enter your username."),
  password: z.string().min(1, "Enter your password."),
});
type Values = z.infer<typeof schema>;

export function LoginForm() {
  const router = useRouter();
  const setMe = useSetMe();
  const [error, setError] = useState<unknown>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<Values>({ resolver: zodResolver(schema) });

  const onSubmit = handleSubmit(async (values) => {
    setError(null);
    try {
      const me = await api<Me>("/auth/login/", { method: "POST", body: values });
      setMe(me);
      router.replace("/erp");
    } catch (e) {
      setError(e);
    }
  });

  return (
    <form onSubmit={onSubmit} className="space-y-4" noValidate>
      <ErrorNotice error={error} />
      <Field label="Username" htmlFor="username" error={errors.username?.message}>
        <Input id="username" autoComplete="username" autoFocus aria-invalid={!!errors.username} {...register("username")} />
      </Field>
      <Field label="Password" htmlFor="password" error={errors.password?.message}>
        <Input
          id="password"
          type="password"
          autoComplete="current-password"
          aria-invalid={!!errors.password}
          {...register("password")}
        />
      </Field>
      <Button type="submit" className="w-full" disabled={isSubmitting}>
        {isSubmitting ? "Signing in…" : "Sign in"}
      </Button>
      <p className="text-center text-sm">
        <Link href="/reset-password" className="text-blue hover:underline">
          Forgot your password?
        </Link>
      </p>
    </form>
  );
}
