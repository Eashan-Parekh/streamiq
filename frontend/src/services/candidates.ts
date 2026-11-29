import type { Candidate } from "../types";
import { clock } from "./format";

export type Tier = "strong" | "moderate" | "weak";
export const tierOf = (score: number): Tier => (score >= 75 ? "strong" : score >= 60 ? "moderate" : "weak");
export const TIERS: Record<Tier, { label: string; range: string; bar: string; text: string }> = {
  strong: { label: "Strong", range: "75+", bar: "bg-accent", text: "text-ink" },
  moderate: { label: "Moderate", range: "60–74", bar: "bg-soft", text: "text-ink" },
  weak: { label: "Weak", range: "under 60", bar: "bg-faint", text: "text-soft" },
};

/** Match every search word against the explanation, chat excerpts, channel, time and ID. */
export function matches(c: Candidate, query: string): boolean {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const text = [c.channel, c.candidate_id, clock(c.peak, c.timing), ...c.reasons, ...c.excerpts.flatMap((e) => [e.username, e.text])]
    .join("\n").toLowerCase();
  return words.every((word) => text.includes(word));
}

export function download(filename: string, content: string, type = "application/json") {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const link = Object.assign(document.createElement("a"), { href: url, download: filename });
  link.click();
  URL.revokeObjectURL(url);
}
