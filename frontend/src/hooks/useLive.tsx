import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import type { Candidate, LiveMessage, LiveStats, Point } from "../types";

interface Live {
  online: boolean; // WebSocket to the local backend
  stats: LiveStats | null;
  error: string | null;
  chart: Point[];
  messages: LiveMessage[];
  candidates: Candidate[];
  notices: Candidate[];
  dismiss: (id: string) => void;
}

const Context = createContext<Live | null>(null);

export function LiveProvider({ children }: { children: ReactNode }) {
  const [online, setOnline] = useState(false);
  const [stats, setStats] = useState<LiveStats | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [chart, setChart] = useState<Point[]>([]);
  const [messages, setMessages] = useState<LiveMessage[]>([]);
  const [candidates, setCandidates] = useState<Candidate[]>([]);
  const [notices, setNotices] = useState<Candidate[]>([]);
  const recording = useRef<string | null>(null);

  useEffect(() => {
    let socket: WebSocket;
    let timer: number;
    let closed = false;
    let delay = 500;

    const applyStats = (next: LiveStats) => {
      // A new recording starts with an empty candidate list.
      const id = next.recording?.session_id ?? null;
      if (id && id !== recording.current) {
        setCandidates([]);
        setNotices([]);
      }
      if (id) recording.current = id;
      setStats(next);
    };

    const open = () => {
      socket = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/ws`);
      socket.onopen = () => { setOnline(true); delay = 500; };
      socket.onclose = () => {
        setOnline(false);
        if (!closed) timer = window.setTimeout(open, (delay = Math.min(delay * 2, 8000)));
      };
      socket.onmessage = (event) => {
        const data = JSON.parse(event.data);
        if (data.type === "snapshot") {
          recording.current = data.stats.recording?.session_id ?? null;
          setStats(data.stats); setError(data.error); setChart(data.chart);
          setMessages(data.messages); setCandidates(data.candidates);
        } else if (data.type === "stats") {
          applyStats(data.stats);
          const point: Point | null = data.point;
          if (point) setChart((c) => (c.at(-1)?.ts === point.ts ? c : [...c, point].slice(-600)));
        } else if (data.type === "status") {
          applyStats(data.stats); setError(data.error);
          if (data.state === "disconnected") { setChart([]); setMessages([]); }
        } else if (data.type === "messages") {
          setMessages((m) => [...m, ...data.messages].slice(-200));
        } else if (data.type === "candidate") {
          const candidate: Candidate = data.candidate;
          // Updates for other sessions (e.g. clips from watched channels) must not join this list.
          setCandidates((list) => data.new || list.some((c) => c.candidate_id === candidate.candidate_id)
            ? [candidate, ...list.filter((c) => c.candidate_id !== candidate.candidate_id)].sort((a, b) => b.peak - a.peak)
            : list);
          if (data.new) setNotices((n) => [candidate, ...n].slice(0, 3));
          else setNotices((n) => n.map((c) => (c.candidate_id === candidate.candidate_id ? candidate : c)));
        }
      };
    };
    open();
    return () => { closed = true; clearTimeout(timer); socket.close(); };
  }, []);

  const dismiss = (id: string) => setNotices((n) => n.filter((c) => c.candidate_id !== id));
  return <Context.Provider value={{ online, stats, error, chart, messages, candidates, notices, dismiss }}>{children}</Context.Provider>;
}

export function useLive(): Live {
  const value = useContext(Context);
  if (!value) throw new Error("useLive must be used inside LiveProvider");
  return value;
}
