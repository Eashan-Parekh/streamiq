import { useEffect, useRef, useState } from "react";
import { api } from "../services/api";
import { clock, dateTime, duration } from "../services/format";
import type { Candidate, Excerpt } from "../types";
import { Breakdown } from "./charts";
import { ClipButton } from "./ClipButton";
import { Button } from "./ui";

export function ChatLines({ lines, timing, highlight }: { lines: Excerpt[]; timing: Candidate["timing"]; highlight?: [number, number] }) {
  return (
    <ul className="space-y-0.5 font-mono text-xs leading-relaxed">
      {lines.map((m, i) => (
        <li key={i} className={`flex gap-2 rounded px-1 ${highlight && m.ts >= highlight[0] && m.ts <= highlight[1] ? "bg-raised" : ""}`}>
          <span className="shrink-0 text-mute tabular-nums">{clock(m.ts, timing)}</span>
          <span className="min-w-0 break-words"><span className="text-accent">{m.username}</span> <span className="text-soft">{m.text}</span></span>
        </li>
      ))}
    </ul>
  );
}

export function CandidateCard({ candidate: c, rank, open, onToggle, sessionId }: {
  candidate: Candidate; rank?: number; open: boolean; onToggle: () => void; sessionId?: string;
}) {
  const [context, setContext] = useState<Excerpt[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const element = useRef<HTMLElement>(null);
  const wasOpen = useRef(open);

  useEffect(() => {
    if (open && !wasOpen.current) element.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
    wasOpen.current = open;
  }, [open]);

  const loadContext = async () => {
    setLoading(true);
    try {
      const result = await api.sessionMessages(sessionId!, c.start, c.end);
      setContext(result.messages); setError(null);
    } catch (e) { setError((e as Error).message); }
    setLoading(false);
  };

  return (
    <article ref={element} className={`rounded-xl border bg-panel ${open ? "border-line-strong" : "border-line"}`}>
      <button type="button" onClick={onToggle} aria-expanded={open} className="flex w-full items-center gap-4 rounded-xl px-4 py-3 text-left hover:bg-raised/50">
        {rank !== undefined && <span className="w-6 shrink-0 text-sm text-mute tabular-nums">#{rank}</span>}
        <span className="w-14 shrink-0">
          <span className="block text-2xl font-semibold tabular-nums">{Math.round(c.score)}</span>
          <span className="mt-1 block h-1 rounded-sm bg-raised"><span className="block h-full rounded-sm bg-score" style={{ width: `${c.score}%` }} /></span>
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-baseline gap-x-3 text-sm font-medium">
            <span className="tabular-nums">{clock(c.peak, c.timing)}</span>
            <span className="text-xs font-normal text-mute">{duration(c.duration_seconds)} clip · {c.message_count} msgs · {c.unique_chatters} chatters</span>
            {!c.final && <span className="rounded border border-warn/40 px-1.5 text-[11px] font-normal text-warn">still developing</span>}
          </span>
          <span className="mt-0.5 block truncate text-xs text-soft">{c.reasons[0]}</span>
        </span>
        <span aria-hidden className="text-mute">{open ? "▴" : "▾"}</span>
      </button>
      {c.live && <div className="px-4 pb-3"><ClipButton candidate={c} /></div>}
      {open && (
        <div className="grid gap-5 border-t border-line p-4 lg:grid-cols-2">
          <div className="space-y-4">
            <div>
              <h3 className="mb-2 text-xs font-medium text-mute">Why this was selected</h3>
              <ul className="list-disc space-y-1 pl-4 text-sm text-soft">{c.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
            </div>
            <div>
              <h3 className="mb-2 text-xs font-medium text-mute">Metric breakdown (0–100)</h3>
              <Breakdown scores={c.component_scores} />
            </div>
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
              <dt className="text-mute">Clip interval</dt><dd>{dateTime(c.start, c.timing)} → {clock(c.end, c.timing)}</dd>
              <dt className="text-mute">Spike detected</dt><dd>{clock(c.event_start, c.timing)} → {clock(c.event_end, c.timing)}</dd>
              <dt className="text-mute">Peak</dt><dd>{clock(c.peak, c.timing)}</dd>
              <dt className="text-mute">Candidate ID</dt><dd className="font-mono">{c.candidate_id}</dd>
            </dl>
          </div>
          <div className="min-w-0">
            <div className="mb-2 flex items-center justify-between gap-2">
              <h3 className="text-xs font-medium text-mute">{context ? `All chat in the clip interval (${context.length}); peak window shaded` : "Chat excerpts from the peak"}</h3>
              {sessionId && (
                <Button variant="ghost" className="h-7 text-xs" disabled={loading} onClick={() => (context ? setContext(null) : void loadContext())}>
                  {context ? "Show excerpts" : loading ? "Loading…" : "Show full context"}
                </Button>
              )}
            </div>
            {error && <p className="mb-2 text-xs text-bad">{error}</p>}
            <div className="max-h-80 overflow-y-auto rounded-lg border border-line bg-bg p-2">
              <ChatLines lines={context ?? c.excerpts} timing={c.timing}
                highlight={context ? [Number(c.metrics.window.start), Number(c.metrics.window.end)] : undefined} />
            </div>
          </div>
        </div>
      )}
    </article>
  );
}
