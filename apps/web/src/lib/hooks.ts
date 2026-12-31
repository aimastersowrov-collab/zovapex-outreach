"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSyncExternalStore } from "react";

import { api, ApiError, setActiveOrganization, type Me, type Permission } from "./api";

export function useMe() {
  return useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      const me = await api<Me>("/me");
      setActiveOrganization(me.active_organization_id);
      return me;
    },
  });
}

export function useCan(permission: Permission) {
  return useMe().data?.permissions.includes(permission) ?? false;
}

/** After signing in or out, or changing workspace, nothing cached may be reused. */
export function useEnterWorkspace() {
  const client = useQueryClient();
  return (path = "/dashboard") => {
    client.clear();
    setActiveOrganization(null);
    window.location.assign(path);
  };
}

/** A write that refreshes the listed queries when it succeeds. */
export function useSave<Input, Output = void>(
  send: (input: Input) => Promise<Output>,
  refresh: string[] = [],
) {
  const client = useQueryClient();
  return useMutation<Output, ApiError, Input>({
    mutationFn: send,
    onSuccess: () =>
      Promise.all(refresh.map((key) => client.invalidateQueries({ queryKey: [key] }))),
  });
}

const subscribe = (notify: () => void) => {
  window.addEventListener("hashchange", notify);
  return () => window.removeEventListener("hashchange", notify);
};

/** Secret from an emailed link: undefined while rendering on the server, null when missing. */
export function useHashToken(): string | null | undefined {
  return useSyncExternalStore<string | null | undefined>(
    subscribe,
    () => new URLSearchParams(window.location.hash.slice(1)).get("token"),
    () => undefined,
  );
}
