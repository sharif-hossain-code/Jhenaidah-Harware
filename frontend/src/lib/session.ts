"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "./api";
import type { Me } from "./types";

export const ME_KEY = ["auth", "me"] as const;

export function useMe() {
  return useQuery({ queryKey: ME_KEY, queryFn: () => api<Me>("/auth/me/") });
}

export function useSetMe() {
  const client = useQueryClient();
  return (me: Me | null) => {
    if (me) client.setQueryData(ME_KEY, me);
    else client.clear();
  };
}
