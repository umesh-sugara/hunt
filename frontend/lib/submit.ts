"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";

export type Application = {
  id: string;
  job_id: string;
  tier: string;
  status: string;
  platform: string;
  skip_reason: string | null;
  attempted_at: string;
  submitted_at: string | null;
  error: string | null;
  confirmation_url: string | null;
  confirmation_screenshot_path: string | null;
};

export type RateLimit = {
  platform: string;
  date_iso: string;
  used: number;
  cap: number;
};

export type KillSwitch = {
  enabled: boolean;
  reason: string;
  set_at: string | null;
};

export type BlacklistEntry = {
  id: string;
  user_id: string | null;
  company_name_display: string;
  reason: string;
  added_at: string;
  is_global: boolean;
};

export type RunSummary = {
  user_id: string;
  target_total_today: number;
  mode: "form_fill_only" | "auto_submit";
  candidates_considered: number;
  submitted: number;
  prepared: number;
  skipped_blacklist: number;
  skipped_kill_switch: number;
  skipped_active_hours: number;
  skipped_rate_limit: number;
  skipped_critic: number;
  skipped_no_submitter: number;
  failed: number;
  captcha_paused: string[];
};

export function useApplications() {
  return useQuery<Application[]>({
    queryKey: ["applications"],
    queryFn: () => api<Application[]>("/submit/applications?limit=200"),
  });
}

export function useRateLimits() {
  return useQuery<RateLimit[]>({
    queryKey: ["rate_limits"],
    queryFn: () => api<RateLimit[]>("/submit/rate-limits"),
    refetchInterval: 30_000,
  });
}

export function useKillSwitch() {
  return useQuery<KillSwitch>({
    queryKey: ["kill_switch"],
    queryFn: () => api<KillSwitch>("/submit/kill-switch"),
  });
}

export function useSetKillSwitch() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { enabled: boolean; reason?: string }) =>
      api<KillSwitch>("/submit/kill-switch", {
        method: "POST",
        body: JSON.stringify(body),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["kill_switch"] }),
  });
}

export function useBlacklist() {
  return useQuery<BlacklistEntry[]>({
    queryKey: ["blacklist"],
    queryFn: () => api<BlacklistEntry[]>("/submit/blacklist"),
  });
}

export function useAddBlacklist() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { company_name: string; reason?: string }) =>
      api<BlacklistEntry>("/submit/blacklist", {
        method: "POST",
        body: JSON.stringify(body),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["blacklist"] }),
  });
}

export function useDeleteBlacklist() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      api<void>(`/submit/blacklist/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["blacklist"] }),
  });
}

export function useTriggerRun() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (target_total_today: number) =>
      api<RunSummary>("/submit/run", {
        method: "POST",
        body: JSON.stringify({ target_total_today }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["applications"] });
      qc.invalidateQueries({ queryKey: ["rate_limits"] });
      qc.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
}
