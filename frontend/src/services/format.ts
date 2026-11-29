import type { Timing } from "../types";

export function clock(ts: number, timing: Timing = "absolute"): string {
  if (timing === "relative") {
    const t = Math.max(0, Math.floor(ts));
    const pad = (n: number) => String(n).padStart(2, "0");
    return `${Math.floor(t / 3600)}:${pad(Math.floor((t % 3600) / 60))}:${pad(t % 60)}`;
  }
  return new Date(ts * 1000).toLocaleTimeString([], { hour12: false });
}

export const dateTime = (ts: number, timing: Timing = "absolute") =>
  timing === "relative" ? `${clock(ts, timing)} into stream` : `${new Date(ts * 1000).toLocaleDateString()} ${clock(ts)}`;

export function duration(seconds: number): string {
  const s = Math.round(seconds);
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m ${s % 60}s`;
  return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
}

export const number = (n: number) => n.toLocaleString();

export const bytes = (n: number) => (n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(0)} KB` : `${(n / 1048576).toFixed(1)} MB`);
