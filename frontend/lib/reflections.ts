"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "./api";

export type Stats = {
  user_id: string; total_jobs: number;
  by_status: Record<string, number>; by_source: Record<string, number>;
  response_rate: number; avg_match_score: number; avg_legitimacy_score: number;
  avg_rank_score: number; interview_count: number; offer_count: number;
  rejection_count: number; ghost_count: number;
};
export type ThresholdSuggestion = { match_threshold: number; legitimacy_threshold: number; notes: string[] };
export type Digest = {
  headline: string; insights: string[]; next_focus: string;
  stats: Stats; threshold_suggestion: ThresholdSuggestion; generated_at: string;
};

export function useStats() {
  return useQuery<Stats>({ queryKey: ["reflect_stats"], queryFn: () => api<Stats>("/reflections/stats") });
}
export function useDigest() {
  return useQuery<Digest>({ queryKey: ["reflect_digest"], queryFn: () => api<Digest>("/reflections/digest") });
}
