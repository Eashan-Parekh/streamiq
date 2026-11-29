import { ChevronDown, ChevronUp, Copy, Download, X } from "lucide-react";
import { memo, useEffect, useMemo, useState, type ReactNode } from "react";
import { toast } from "../hooks/useToast";
import { api } from "../services/api";
import { download, TIERS, tierOf } from "../services/candidates";
import { clock, dateTime, duration } from "../services/format";
import type { Analysis, Candidate, Excerpt } from "../types";
import { Score } from "./candidates";
import { SIGNALS, Timeline } from "./charts";
import { ClipButton } from "./ClipButton";
import { Badge, Button, cx, Tooltip } from "./ui";

function Section({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <section className="border-t border-line px-4 py-3.5">
      <div className="mb-2 flex min-h-6 items-center justify-between gap-2">
        <h3 className="text-xs font-semibold tracking-wide text-soft">{title}</h3>{aside}
      </div>
      {children}
    </section>
  );
}

function highlight(text: string, query: string): ReactNode {
  const words = query.trim().split(/\s+/).filter(Boolean).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (!words.length) return text;
  return text.split(new RegExp(`(${words.join("|")})`, "gi")).map((part, i) =>
    i % 2 ? <mark key={i} className="rounded-sm bg-accent/30 text-ink">{part}</mark> : part);
}

const ChatLines = memo(function ChatLines({ lines, timing, window, query }: { lines: Excerpt[]; timing: Candidate["timing"]; window?: [number, number]; query: string }) {
  return (
    <ul className="max-h-72 overflow-y-auto rounded-md border border-line bg-bg py-1 text-xs">
      {lines.map((m, i) => (
        <li key={`${m.ts}-${m.username}-${i}`} className={cx("flex gap-2 border-l-2 px-2 py-px", window && m.ts >= window[0] && m.ts <= window[1] ? "border-accent bg-raised" : "border-transparent")}>
          <span className="num shrink-0 text-[11px] leading-5 text-mute">{clock(m.ts, timing)}</span>
          <span className="min-w-0 break-words"><span className="font-medium text-ink">{highlight(m.username, query)}</span> <span className="text-soft">{highlight(m.text, query)}</span></span>
        </li>
      ))}
    </ul>
  );
});

/** Share of the final score each factor contributes, using the weights of this analysis. */
function Factors({ candidate, weights }: { candidate: Candidate; weights?: Record<string, number> }) {
  const scores = candidate.component_scores;
  const present = SIGNALS.filter(([key]) => key in scores);
  const total = weights ? present.reduce((sum, [key]) => sum + (weights[key] ?? 0), 0) : 0;
  return (
    <table className="w-full text-xs">
      <thead className="text-[11px] text-mute">
        <tr><th className="pb-1 text-left font-normal">Factor</th><th className="w-2/5 pb-1 text-left font-normal">Strength (0–100)</th><th className="pb-1" />
          {total > 0 && <><th className="pb-1 text-right font-normal">Weight</th><th className="pb-1 text-right font-normal">Points</th></>}</tr>
      </thead>
      <tbody>
        {present.map(([key, label]) => (
          <tr key={key}>
            <td className="py-1 text-soft">{label}</td>
            <td className="py-1 pr-2"><div className="h-1 rounded-full bg-line"><div className="h-full rounded-full bg-soft" style={{ width: `${scores[key]}%` }} /></div></td>
            <td className="num w-8 py-1 text-right">{Math.round(scores[key])}</td>
            {total > 0 && <>
              <td className="num py-1 pl-3 text-right text-mute">{Math.round((100 * (weights![key] ?? 0)) / total)}%</td>
              <td className="num py-1 pl-3 text-right">{(((weights![key] ?? 0) / total) * scores[key]).toFixed(1)}</td>
            </>}
          </tr>
        ))}
        {total > 0 && <tr className="border-t border-line"><td className="pt-1.5 font-medium" colSpan={4}>Score</td><td className="num pt-1.5 text-right font-medium">{candidate.score.toFixed(1)}</td></tr>}
      </tbody>
    </table>
  );
}

function Measurements({ candidate: c }: { candidate: Candidate }) {
  const w = c.metrics.window as Record<string, number | string | null>;
  const b = c.metrics.baseline;
  const width = Number(w.end) - Number(w.start);
  const rows: [string, unknown, number | undefined][] = [
    ["Messages counted", w.counted_messages, b.messages], ["Unique chatters", w.unique_users, b.unique_users],
    ["Emote messages", w.counted_emote_messages, b.emote_messages], ["Reaction messages", w.counted_reaction_messages, b.reaction_messages],
  ];
  return (
    <>
      <table className="w-full text-xs">
        <thead className="text-[11px] text-mute"><tr><th className="pb-1 text-left font-normal">Peak {width}s window</th><th className="pb-1 text-right font-normal">Peak</th><th className="pb-1 text-right font-normal">Expected</th><th className="pb-1 text-right font-normal">Change</th></tr></thead>
        <tbody>
          {rows.map(([label, value, usual]) => (
            <tr key={label}>
              <td className="py-0.5 text-soft">{label}</td>
              <td className="num py-0.5 text-right">{String(value ?? "—")}</td>
              <td className="num py-0.5 text-right text-mute">{usual === undefined ? "—" : usual.toFixed(1)}</td>
              <td className="num py-0.5 text-right">{usual !== undefined && usual >= 1 ? `${(Number(value) / usual).toFixed(1)}×` : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <dl className="mt-2.5 grid grid-cols-[auto_1fr] gap-x-4 gap-y-0.5 text-xs">
        <dt className="text-mute">Most shared emote</dt><dd className="min-w-0 break-words">{w.top_emote ? `${w.top_emote} · ${w.top_emote_users} chatters` : "—"}</dd>
        <dt className="text-mute">Most repeated phrase</dt><dd className="min-w-0 break-words">{w.top_phrase ? `“${w.top_phrase}” · ${w.top_phrase_users} chatters` : "—"}</dd>
        <dt className="text-mute">Elevated for</dt><dd className="num">{duration(c.metrics.elevated_seconds)}</dd>
        <dt className="text-mute">Window score / threshold</dt><dd className="num">{c.metrics.instant_score} / {c.metrics.threshold}</dd>
      </dl>
    </>
  );
}

export function CandidateDetail({ candidate: c, rank, analysis, query = "", onClose, onStep }: {
  candidate: Candidate; rank?: number; analysis?: Analysis | null; query?: string; onClose?: () => void; onStep?: (direction: 1 | -1) => void;
}) {
  const [context, setContext] = useState<Excerpt[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const sessionId = analysis?.session_id;
  useEffect(() => { setContext(null); setError(null); }, [c.candidate_id]);

  const nearby = useMemo(
    () => analysis?.timeline.filter((p) => p.ts >= c.start - 60 && p.ts <= c.end + 60) ?? [],
    [analysis?.timeline, c.start, c.end]);

  const showContext = async () => {
    setLoading(true);
    try { setContext((await api.sessionMessages(sessionId!, c.start, c.end)).messages); setError(null); }
    catch (e) { setError((e as Error).message); }
    setLoading(false);
  };
  const copy = async () => {
    const text = `${c.channel ?? "Stream"} · peak ${dateTime(c.peak, c.timing)} · clip ${clock(c.start, c.timing)}–${clock(c.end, c.timing)} · score ${Math.round(c.score)}\n${c.reasons.join("\n")}`;
    try { await navigator.clipboard.writeText(text); toast("Summary copied."); } catch { toast("The browser blocked copying.", "bad"); }
  };
  const tier = TIERS[tierOf(c.score)];

  return (
    <div key={c.candidate_id} className="animate-fade">
      <div className="flex items-start gap-4 px-4 py-3.5">
        <Score value={c.score} large />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <h2 className="num text-sm font-medium">{clock(c.peak, c.timing)}</h2>
            <Badge tone={tierOf(c.score) === "strong" ? "accent" : "neutral"}>{tier.label}</Badge>
            {rank !== undefined && <Badge>Rank {rank}</Badge>}
            {!c.final && <Badge tone="warn">Developing</Badge>}
          </div>
          <p className="mt-0.5 truncate text-xs text-mute">{c.channel ?? "Unknown channel"} · {c.message_count} messages · {c.unique_chatters} chatters</p>
        </div>
        <div className="flex gap-0.5">
          {onStep && <><Button size="sm" variant="ghost" icon={ChevronUp} aria-label="Previous candidate" onClick={() => onStep(-1)} /><Button size="sm" variant="ghost" icon={ChevronDown} aria-label="Next candidate" onClick={() => onStep(1)} /></>}
          {onClose && <Button size="sm" variant="ghost" icon={X} aria-label="Close details" onClick={onClose} />}
        </div>
      </div>

      <dl className="grid grid-cols-3 gap-px border-t border-line bg-line text-xs">
        {[["Clip start", clock(c.start, c.timing)], ["Peak", clock(c.peak, c.timing)], ["Clip end", clock(c.end, c.timing)]].map(([label, value]) => (
          <div key={label} className="bg-panel px-4 py-2"><dt className="text-[11px] text-mute">{label}</dt><dd className="num">{value}</dd></div>
        ))}
      </dl>

      {c.live && <div className="border-t border-line px-4 py-3 empty:hidden"><ClipButton candidate={c} /></div>}

      <Section title="Why it was flagged">
        <ul className="space-y-1 text-xs">{c.reasons.map((r) => <li key={r} className="flex gap-2"><span aria-hidden className="mt-2 size-1 shrink-0 rounded-full bg-mute" /><span className="min-w-0 break-words">{r}</span></li>)}</ul>
      </Section>
      {nearby.length > 4 && analysis && (
        <Section title="Around this moment">
          <Timeline points={nearby} timing={c.timing} height={110} selected={c.candidate_id} markers={[{ id: c.candidate_id, ts: c.peak, from: c.event_start, to: c.event_end }]} />
        </Section>
      )}
      <Section title="Score factors" aside={<Tooltip text="Each factor's strength × its weight. The points add up to the score."><span tabIndex={0} className="text-[11px] text-mute underline decoration-dotted">How is this scored?</span></Tooltip>}>
        <Factors candidate={c} weights={analysis?.settings.weights} />
      </Section>
      <Section title="Measurements"><Measurements candidate={c} /></Section>
      <Section title={context ? `All chat in the clip (${context.length})` : "Chat at the peak"}
        aside={sessionId && <Button size="sm" variant="ghost" busy={loading} onClick={() => (context ? setContext(null) : void showContext())}>{context ? "Show excerpts" : "Show full context"}</Button>}>
        {error && <p role="alert" className="mb-2 text-xs text-bad">{error}</p>}
        <ChatLines lines={context ?? c.excerpts} timing={c.timing} query={query} window={context ? [Number(c.metrics.window.start), Number(c.metrics.window.end)] : undefined} />
      </Section>
      <Section title="Export this moment">
        <div className="flex flex-wrap gap-2">
          <Button size="sm" icon={Download} onClick={() => download(`streamiq_${c.channel ?? "chat"}_${c.candidate_id}.json`, JSON.stringify(context ? { ...c, context } : c, null, 2))}>JSON</Button>
          <Button size="sm" icon={Copy} onClick={() => void copy()}>Copy summary</Button>
        </div>
        <p className="num mt-2 text-[11px] text-faint">ID {c.candidate_id}</p>
      </Section>
    </div>
  );
}

/** Slide-over used where there is no room for a side panel. */
export function Drawer({ onClose, children }: { onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-40" role="dialog" aria-modal="true" aria-label="Candidate details">
      <button type="button" aria-label="Close details" tabIndex={-1} onClick={onClose} className="absolute inset-0 animate-fade bg-black/60" />
      <div className="absolute inset-y-0 right-0 w-full max-w-lg animate-slide overflow-y-auto border-l border-line-strong bg-panel">{children}</div>
    </div>
  );
}
