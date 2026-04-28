"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";

export type Skill = { name: string; category?: string | null; years?: number | null };
export type Experience = {
  title: string; company: string;
  start_date?: string | null; end_date?: string | null;
  description?: string | null; skills?: string[];
};
export type Project = {
  name: string; url?: string | null; description?: string | null;
  impact?: string | null; stars?: number | null; primary_language?: string | null;
  skills?: string[];
};
export type Persona = {
  user_id: string;
  updated_at: string;
  full_name?: string | null;
  headline?: string | null;
  location?: string | null;
  summary?: string | null;
  skills: Skill[];
  experiences: Experience[];
  projects: Project[];
  educations: { degree: string; institution: string; field?: string | null; start_year?: number | null; end_year?: number | null }[];
  extracurriculars: { activity: string; role?: string | null; start_year?: number | null; end_year?: number | null }[];
  certifications: { name: string; issuer?: string | null; year?: number | null }[];
};

export function usePersona() {
  return useQuery<Persona | null>({
    queryKey: ["persona"],
    queryFn: async () => {
      try {
        return await api<Persona>("/persona");
      } catch {
        return null;
      }
    },
  });
}

export function useIngestGitHub() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { username: string }) =>
      api<Persona>("/persona/ingest/github", { method: "POST", body: JSON.stringify(body) }),
    onSuccess: (data) => qc.setQueryData(["persona"], data),
  });
}

export function useIngestLinkedIn() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (raw: unknown) =>
      api<Persona>("/persona/ingest/linkedin", { method: "POST", body: JSON.stringify({ raw }) }),
    onSuccess: (data) => qc.setQueryData(["persona"], data),
  });
}

export function useIngestResume() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (file: File) => {
      const fd = new FormData();
      fd.append("file", file);
      const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8005";
      const res = await fetch(`${API_BASE}/persona/ingest/resume`, {
        method: "POST",
        body: fd,
        credentials: "include",
      });
      if (!res.ok) throw new Error(await res.text());
      return (await res.json()) as Persona;
    },
    onSuccess: (data) => qc.setQueryData(["persona"], data),
  });
}
