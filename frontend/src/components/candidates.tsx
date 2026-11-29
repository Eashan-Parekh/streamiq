import { memo } from "react";
import { clock } from "../services/format";
import { TIERS, tierOf } from "../services/candidates";
import type { Candidate } from "../types";
import { Badge, cx } from "./ui";

export function Score({ value, large }: { value: number; large?: boolean }) {
  const tier = TIERS[tierOf(value)];
  return (
    <span className={cx("inline-block", large ? "w-16" : "w-9")} title={`${tier.label} (${tier.range})`}>
      <span className={cx("num block leading-tight font-medium", large ? "text-3xl" : "text-[15px]", tier.text)}>{Math.round(value)}</span>
      <span className="mt-1 block h-0.5 rounded-full bg-line"><span className={cx("block h-full rounded-full", tier.bar)} style={{ width: `${value}%` }} /></span>
      <span className="sr-only">{tier.label}</span>
    </span>
  );
}

export function ClipBadge({ candidate }: { candidate: Candidate }) {
  const status = candidate.clip?.status;
  if (!status) return null;
  return <Badge tone={status === "ready" ? "good" : status === "failed" ? "bad" : "warn"}>{status === "ready" ? "Clipped" : status === "failed" ? "Clip failed" : "Clip pending"}</Badge>;
}

/** A compact detection row used outside the main candidates table. */
export const DetectionRow = memo(function DetectionRow({ candidate: c, onOpen, selected }: { candidate: Candidate; onOpen: (c: Candidate) => void; selected?: boolean }) {
  return (
    <li className="animate-enter">
      <button type="button" onClick={() => onOpen(c)}
        className={cx("grid w-full grid-cols-[2.25rem_4.5rem_1fr_auto] items-center gap-3 px-3.5 py-2 text-left transition-colors duration-150 hover:bg-raised", selected && "bg-raised")}>
        <Score value={c.score} />
        <span><span className="num block text-xs">{clock(c.peak, c.timing)}</span><span className="block truncate text-[11px] text-mute">{c.channel ?? "unknown"}</span></span>
        <span className="line-clamp-2 min-w-0 text-xs text-soft">{c.reasons[0]}</span>
        <span className="flex gap-1.5">{!c.final && <Badge tone="warn">Developing</Badge>}<ClipBadge candidate={c} /></span>
      </button>
    </li>
  );
});
