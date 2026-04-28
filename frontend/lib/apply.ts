"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";

export type ResumeBlock = { heading: string; bullets: string[]; body?: string | null };
export type TailoredResume = {
  full_name: string; headline: string; contact_line?: string | null;
  summary: string; blocks: ResumeBlock[];
};
export type CriticVerdict = { verdict: "pass" | "revise" | "block"; score: number; issues: string[] };
export type TailoredArtifact = {
  id: string; user_id: string; job_id: string;
  resume: TailoredResume; cover_letter: string;
  critic_verdict: CriticVerdict; revision_count: number;
  pdf_url: string | null; created_at: string;
};

export function useTailorJob() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (jobId: string) => api<TailoredArtifact>(`/apply/${jobId}/tailor`, { method: "POST" }),
    onSuccess: (_data, jobId) => qc.invalidateQueries({ queryKey: ["tailored", jobId] }),
  });
}
