import { useEffect } from "react";
import type { Candidate, LiveMessage, LiveStats, Point } from "../types";
import { createStore } from "./store";

export type FeedMessage = LiveMessage & { key: string };

interface Live {
  online: boolean; // WebSocket to the local backend
  stats: LiveStats | null;
  error: string | null;
  chart: Point[];
  messages: FeedMessage[];
  candidates: Candidate[]; // detections of the manual capture
  notices: Candidate[];
  revision: number; // bumps on every candidate event, including watched channels
}

const store = createStore<Live>({ online: false, stats: null, error: null, chart: [], messages: [], candidates: [], notices: [], revision: 0 });
export const useLive = store.use;
export const dismissNotice = (id: string) => store.set((s) => ({ notices: s.notices.filter((c) => c.candidate_id !== id) }));

let sequence = 0;
const keyed = (list: LiveMessage[]): FeedMessage[] => list.map((m) => ({ ...m, key: m.id ?? `m${sequence++}` }));

/** Open the live WebSocket once for the whole app, reconnecting with backoff. */
export function useLiveConnection() {
  useEffect(() => {
    let socket: WebSocket;
    let timer: number;
    let closed = false;
    let delay = 500;
    let recording: string | null = null;

    const applyStats = (stats: LiveStats) => {
      // A new recording starts with an empty candidate list.
      const id = stats.recording?.session_id ?? null;
      if (id && id !== recording) store.set({ candidates: [], notices: [] });
      if (id) recording = id;
      store.set({ stats });
    };

    const open = () => {
      socket = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/ws`);
      socket.onopen = () => { store.set({ online: true }); delay = 500; };
      socket.onclose = () => {
        if (closed) return;
        store.set({ online: false });
        timer = window.setTimeout(open, (delay = Math.min(delay * 2, 8000)));
      };
      socket.onmessage = (event) => {
        const data = JSON.parse(event.data);
        if (data.type === "snapshot") {
          recording = data.stats.recording?.session_id ?? null;
          store.set({ stats: data.stats, error: data.error, chart: data.chart, messages: keyed(data.messages), candidates: data.candidates });
        } else if (data.type === "stats") {
          applyStats(data.stats);
          const point: Point | null = data.point;
          if (point && store.get().chart.at(-1)?.ts !== point.ts) store.set((s) => ({ chart: [...s.chart, point].slice(-600) }));
        } else if (data.type === "status") {
          applyStats(data.stats);
          store.set({ error: data.error });
          if (data.state === "disconnected") store.set({ chart: [], messages: [] });
        } else if (data.type === "messages") {
          store.set((s) => ({ messages: [...s.messages, ...keyed(data.messages)].slice(-200) }));
        } else if (data.type === "candidate") {
          const candidate: Candidate = data.candidate;
          const same = (c: Candidate) => c.candidate_id === candidate.candidate_id;
          store.set((s) => ({
            revision: s.revision + 1,
            // Updates for other sessions (e.g. clips from watched channels) must not join this list.
            candidates: data.new || s.candidates.some(same)
              ? [candidate, ...s.candidates.filter((c) => !same(c))].sort((a, b) => b.peak - a.peak)
              : s.candidates,
            notices: data.new ? [candidate, ...s.notices].slice(0, 3) : s.notices.map((c) => (same(c) ? candidate : c)),
          }));
        }
      };
    };
    open();
    return () => { closed = true; clearTimeout(timer); socket.close(); };
  }, []);
}
