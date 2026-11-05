"use client";

import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, API_BASE } from "./api";

export type AgentEvent = {
  id: string;
  kind: string;
  agent: string;
  summary: string;
  severity: "info" | "warn" | "block";
  payload: Record<string, unknown>;
  occurred_at: string;
};

export function useEventHistory() {
  return useQuery<AgentEvent[]>({
    queryKey: ["cockpit_history"],
    queryFn: () => api<AgentEvent[]>("/cockpit/events?limit=200"),
  });
}

export function useEventStream(): AgentEvent[] {
  const [events, setEvents] = useState<AgentEvent[]>([]);

  useEffect(() => {
    const es = new EventSource(`${API_BASE}/cockpit/stream`, { withCredentials: true });
    es.onmessage = (msg) => {
      try {
        const evt = JSON.parse(msg.data) as AgentEvent;
        setEvents((prev) => [evt, ...prev].slice(0, 500));
      } catch {
        /* ignore */
      }
    };
    es.onerror = () => {
      // EventSource auto-reconnects; nothing to do here for v1
    };
    return () => es.close();
  }, []);

  return events;
}
