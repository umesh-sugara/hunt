"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";

export type Job = {
  id: string;
  title: string;
  company: string;
  url: string;
  location?: string | null;
  remote: boolean;
  description: string;
  legitimacy_score: number;
  legitimacy_reasons: string[];
  match_score: number;
  rank_score: number;
  salary_min?: number | null;
  salary_max?: number | null;
  posted_at?: string | null;
  discovered_at: string;
  status: string;
};

export function useJobs(opts?: { minMatch?: number; minLegit?: number; limit?: number }) {
  const params = new URLSearchParams();
  if (opts?.minMatch) params.set("min_match", String(opts.minMatch));
  if (opts?.minLegit) params.set("min_legitimacy", String(opts.minLegit));
  if (opts?.limit) params.set("limit", String(opts.limit));
  const qs = params.toString() ? "?" + params.toString() : "";

  return useQuery<Job[]>({
    queryKey: ["jobs", opts],
    queryFn: () => api<Job[]>(`/jobs${qs}`),
  });
}

export function useTriggerHunt() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { query?: string; use_remotive?: boolean; per_source_limit?: number }) =>
      api<Job[]>("/jobs/hunt", { method: "POST", body: JSON.stringify(body) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["jobs"] }),
  });
}

export function useIngestUrl() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (url: string) =>
      api<Job>("/jobs/ingest-url", { method: "POST", body: JSON.stringify({ url }) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["jobs"] }),
  });
}

export function useShortlistJob() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api<Job>(`/jobs/${id}/shortlist`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["jobs"] }),
  });
}
