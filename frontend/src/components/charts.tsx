import { Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { clock } from "../services/format";
import type { Point, Timing } from "../types";
import { Empty } from "./ui";

const ACCENT = "#8b7cf6", SCORE = "#c98500", GRID = "#212329", MUTE = "#737987", BASE = "#a8adb9";

/** Break lines across capture gaps instead of drawing through them. */
function withGaps(points: Point[]): Point[] {
  if (points.length < 3) return points;
  const spacing = points.slice(1).map((p, i) => p.ts - points[i].ts).sort((a, b) => a - b);
  const limit = Math.max(30, spacing[Math.floor(spacing.length / 2)] * 4);
  return points.flatMap((p, i) =>
    i && p.ts - points[i - 1].ts > limit
      ? [{ ts: (p.ts + points[i - 1].ts) / 2, rate: null, unique: 0, baseline: null, score: null }, p]
      : [p]);
}

function Hover({ active, payload, timing }: { active?: boolean; payload?: { payload: Point }[]; timing: Timing }) {
  const p = payload?.[0]?.payload;
  if (!active || !p || p.rate === null) return null;
  const row = (label: string, value: string) => (
    <div className="flex justify-between gap-6"><span className="text-mute">{label}</span><span className="tabular-nums">{value}</span></div>
  );
  return (
    <div className="rounded-lg border border-line-strong bg-raised px-3 py-2 text-xs shadow-xl">
      <div className="mb-1 font-medium">{clock(p.ts, timing)}</div>
      {row("Messages/s", p.rate.toFixed(1))}
      {row("Baseline", p.baseline === null ? "building" : p.baseline.toFixed(1))}
      {row("Unique chatters", String(p.unique))}
      {row("Score", p.score === null ? "not scored" : p.score.toFixed(0))}
    </div>
  );
}

interface Props {
  points: Point[]; timing?: Timing; height?: number; markers?: { id: string; ts: number; rank?: number }[];
  selected?: string | null; onSelect?: (id: string) => void;
}

const axis = { stroke: MUTE, fontSize: 11, tickLine: false, axisLine: false } as const;

export function RateChart({ points, timing = "absolute", height = 220, markers = [], selected, onSelect }: Props) {
  if (!points.length) return <Empty title="No activity yet">The chart fills in as chat is analyzed.</Empty>;
  const data = withGaps(points);
  const first = data[0].ts, last = data[data.length - 1].ts;
  return (
    <figure>
      <div className="mb-2 flex gap-4 text-xs text-soft">
        <span className="flex items-center gap-1.5"><i className="h-0.5 w-4 rounded" style={{ background: ACCENT }} />Messages per second</span>
        <span className="flex items-center gap-1.5"><i className="w-4 border-t-2 border-dashed" style={{ borderColor: BASE }} />Expected (baseline)</span>
        {markers.length > 0 && <span className="flex items-center gap-1.5"><i className="h-3 w-0.5 rounded" style={{ background: SCORE }} />Candidate</span>}
      </div>
      <ResponsiveContainer width="100%" height={height}>
        <ComposedChart data={data} margin={{ top: 14, right: 8, bottom: 0, left: -22 }} syncId="activity">
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="ts" type="number" domain={[first, last]} tickFormatter={(t) => clock(t, timing)} minTickGap={48} {...axis} />
          <YAxis {...axis} width={52} />
          <Tooltip content={<Hover timing={timing} />} cursor={{ stroke: MUTE }} isAnimationActive={false} />
          <Area dataKey="rate" stroke={ACCENT} strokeWidth={2} fill={ACCENT} fillOpacity={0.12} dot={false} isAnimationActive={false} />
          <Line dataKey="baseline" stroke={BASE} strokeWidth={1.5} strokeDasharray="4 4" dot={false} isAnimationActive={false} />
          {markers.filter((m) => m.ts >= first && m.ts <= last).map((m) => (
            <ReferenceLine key={m.id} x={m.ts} stroke={SCORE} strokeWidth={selected === m.id ? 3 : 1.5}
              onClick={() => onSelect?.(m.id)} style={{ cursor: onSelect ? "pointer" : undefined }}
              label={m.rank ? { value: `#${m.rank}`, position: "top", fill: "#eceef2", fontSize: 11 } : undefined} />
          ))}
        </ComposedChart>
      </ResponsiveContainer>
    </figure>
  );
}

export function ScoreChart({ points, timing = "absolute", threshold, height = 120 }: Props & { threshold?: number | null }) {
  if (!points.length) return null;
  const data = withGaps(points);
  return (
    <figure>
      <div className="mb-2 text-xs text-soft">Engagement score (0–100){threshold != null && <span className="text-mute"> · dashed line: detection threshold {threshold.toFixed(0)}</span>}</div>
      <ResponsiveContainer width="100%" height={height}>
        <ComposedChart data={data} margin={{ top: 4, right: 8, bottom: 0, left: -22 }} syncId="activity">
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="ts" type="number" domain={[data[0].ts, data[data.length - 1].ts]} tickFormatter={(t) => clock(t, timing)} minTickGap={48} {...axis} />
          <YAxis domain={[0, 100]} ticks={[0, 50, 100]} {...axis} width={52} />
          <Tooltip content={<Hover timing={timing} />} cursor={{ stroke: MUTE }} isAnimationActive={false} />
          <Area dataKey="score" stroke={SCORE} strokeWidth={2} fill={SCORE} fillOpacity={0.12} dot={false} isAnimationActive={false} />
          {threshold != null && <ReferenceLine y={threshold} stroke={BASE} strokeDasharray="4 4" />}
        </ComposedChart>
      </ResponsiveContainer>
    </figure>
  );
}

export const SIGNALS: [string, string][] = [
  ["velocity", "Chat velocity"], ["participation", "Participation"], ["emotes", "Emotes"],
  ["reactions", "Reactions"], ["persistence", "Persistence"],
];

export function Breakdown({ scores }: { scores: Record<string, number> }) {
  return (
    <dl className="space-y-2">
      {SIGNALS.filter(([key]) => key in scores).map(([key, label]) => (
        <div key={key} className="grid grid-cols-[7.5rem_1fr_2.5rem] items-center gap-3 text-xs">
          <dt className="text-soft">{label}</dt>
          <div className="h-2 rounded-sm bg-raised"><div className="h-full rounded-r bg-accent" style={{ width: `${scores[key]}%` }} /></div>
          <dd className="text-right tabular-nums">{Math.round(scores[key])}</dd>
        </div>
      ))}
    </dl>
  );
}
