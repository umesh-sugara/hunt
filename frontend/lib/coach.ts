"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";

export type Question = { id: string; category: string; text: string; rationale?: string | null };
export type AnswerScore = {
  overall: number; star_coverage: number; depth: number; clarity: number; conciseness: number;
  strengths: string[]; suggestions: string[];
};
export type CoachTurn = { question_id: string; answer_text: string; score: AnswerScore | null; answered_at: string };
export type CoachSession = {
  id: string; job_id: string;
  questions: Question[];
  turns: CoachTurn[];
  actual_questions_asked: string[];
  user_rating: number | null;
  user_notes: string | null;
  created_at: string;
  completed_at: string | null;
};

export function useStartCoach() {
  return useMutation({
    mutationFn: (jobId: string) => api<CoachSession>(`/coach/${jobId}/start`, { method: "POST" }),
  });
}

export function useCoachSession(sessionId: string | null) {
  return useQuery<CoachSession | null>({
    enabled: !!sessionId,
    queryKey: ["coach", sessionId],
    queryFn: () => sessionId ? api<CoachSession>(`/coach/${sessionId}`) : Promise.resolve(null),
  });
}

export function useSubmitAnswer(sessionId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { question_id: string; answer_text: string }) =>
      api<CoachSession>(`/coach/${sessionId}/answer`, { method: "POST", body: JSON.stringify(body) }),
    onSuccess: (data) => qc.setQueryData(["coach", sessionId], data),
  });
}

export function useReflect(sessionId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { actual_questions_asked: string[]; user_rating: number; user_notes: string | null }) =>
      api<CoachSession>(`/coach/${sessionId}/reflect`, { method: "POST", body: JSON.stringify(body) }),
    onSuccess: (data) => qc.setQueryData(["coach", sessionId], data),
  });
}
