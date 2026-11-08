"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";

export type Application = {
  id: string;
  job_title: string | null;
  company: string | null;
  submission_certainty: "not_submitted" | "submitted" | "unknown";
  retry_eligible: boolean;
  retry_reason: string | null;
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
  queued_for_review: number;
  skipped_in_review: number;
  skipped_level: number;
  skipped_duplicate: number;
  failed: number;
  captcha_paused: string[];
};

export type PacketReview = {
  id: string;
  job_id: string;
  artifact_id: string;
  platform: string;
  company: string;
  title: string;
  url: string | null;
  status: "pending" | "approved" | "rejected" | "edit_requested" | "auto";
  serious: boolean;
  notes: string | null;
  critic_verdict: string | null;
  critic_score: number | null;
  critic_issues: string[];
  matched_keywords: string[];
  missing_keywords: string[];
  pdf_url: string | null;
  created_at: string;
  reviewed_at: string | null;
  edit_state: string | null;
  edit_started_at: string | null;
  edit_error: string | null;
  replacement_review_id: string | null;
  replacement_artifact_id: string | null;
  parent_review_id: string | null;
};

export type PlatformConfidence = {
  platform: string;
  phase: "review_first" | "trusted_auto";
  approved: number;
  threshold: number;
  pending: number;
  rejected: number;
  auto: number;
};

export function usePendingReviews() {
  return useQuery<PacketReview[]>({
    queryKey: ["reviews", "working"],
    queryFn: () => api<PacketReview[]>("/submit/reviews?working=true"),
    refetchInterval: 5_000,
  });
}

export function useConfidence() {
  return useQuery<PlatformConfidence[]>({
    queryKey: ["confidence"],
    queryFn: () => api<PlatformConfidence[]>("/submit/confidence"),
    refetchInterval: 30_000,
  });
}

export type ReviewDecision =
  | { id: string; action: "approve"; notes?: string }
  | { id: string; action: "reject"; notes?: string; serious: boolean }
  | { id: string; action: "request-edit"; notes: string }
  | { id: string; action: "regenerate" };

export function useDecideReview() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, action, ...body }: ReviewDecision) =>
      api<PacketReview>(`/submit/reviews/${id}/${action}`, {
        method: "POST",
        body: JSON.stringify(body),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["reviews"] });
      qc.invalidateQueries({ queryKey: ["confidence"] });
      qc.invalidateQueries({ queryKey: ["applications"] });
    },
  });
}

export function useApplications() {
  return useQuery<Application[]>({
    queryKey: ["applications"],
    queryFn: () => api<Application[]>("/submit/applications?limit=200"),
    refetchInterval: 5_000,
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
      qc.invalidateQueries({ queryKey: ["reviews"] });
      qc.invalidateQueries({ queryKey: ["confidence"] });
    },
  });
}


export function useRetryApplication() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api<Application>(`/submit/applications/${id}/retry`, {method: "POST"}),
    onSettled: () => {
      qc.invalidateQueries({queryKey: ["applications"]});
      qc.invalidateQueries({queryKey: ["rate_limits"]});
      qc.invalidateQueries({queryKey: ["reviews"]});
    },
  });
}

export type DailySchedule = {
  daily_enabled: boolean;
  daily_hour_ist: number;
  daily_minute_ist: number;
  daily_query: string | null;
  daily_sources: ("remotive" | "linkedin" | "greenhouse" | "lever" | "ashby")[];
  daily_prepare_limit: number;
  daily_email_sync: boolean;
  daily_revision: number;
  worker_configured_enabled: boolean;
  worker_liveness: string;
  worker_liveness_scope: "local_process";
};
export type DailyRun = {
  id: string; date_ist: string; state: string; phase: string;
  summary: Record<string, number>; error: string | null;
};
export function useDailySchedule() {
  return useQuery<DailySchedule>({queryKey:["daily-schedule"], queryFn:()=>api<DailySchedule>("/submit/schedule"),refetchInterval:5000});
}
export function useSaveDailySchedule() {
  const qc=useQueryClient();
  return useMutation({mutationFn:(body: Omit<DailySchedule,"daily_revision"|"worker_configured_enabled"|"worker_liveness"|"worker_liveness_scope">)=>
    api<DailySchedule>("/submit/schedule",{method:"PUT",body:JSON.stringify(body)}),
    onSuccess:()=>qc.invalidateQueries({queryKey:["daily-schedule"]})});
}
export function useDailyRuns() {
  return useQuery<DailyRun[]>({queryKey:["daily-runs"],queryFn:()=>api<DailyRun[]>("/submit/daily-runs"),refetchInterval:10000});
}
