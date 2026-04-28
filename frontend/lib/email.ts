"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";

export type EmailStatus = { connected: boolean; email?: string | null; last_synced_at?: string | null };
export type Interview = {
  id: string; job_id?: string | null; company: string; role?: string | null;
  scheduled_at?: string | null; format?: string | null; link?: string | null;
  notes?: string | null; created_at: string;
};

export function useEmailStatus() {
  return useQuery<EmailStatus>({ queryKey: ["email_status"], queryFn: () => api<EmailStatus>("/email/status") });
}

export function useConnectEmail() {
  return useMutation({
    mutationFn: () => api<{ authorize_url: string }>("/email/connect", { method: "POST" }),
  });
}

export function useSyncEmail() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<{ fetched: number; new: number; invites: number }>("/email/sync", { method: "POST" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["email_status"] });
      qc.invalidateQueries({ queryKey: ["interviews"] });
    },
  });
}

export function useInterviews(opts?: { upcomingOnly?: boolean }) {
  const qs = opts?.upcomingOnly ? "?upcoming_only=true" : "";
  return useQuery<Interview[]>({
    queryKey: ["interviews", opts],
    queryFn: () => api<Interview[]>(`/interviews${qs}`),
  });
}
