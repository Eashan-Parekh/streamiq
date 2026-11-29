import { memo, useMemo } from "react";
import { Area, CartesianGrid, ComposedChart, Line, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Activity } from "lucide-react";
import { clock } from "../services/format";
import type { Point, Timing } from "../types";
import { Empty } from "./ui";

const C = { accent: "var(--color-accent)", grid: "var(--color-line)", mute: "var(--color-mute)", soft: "var(--color-soft)", ink: "var(--color-ink)" };
const axis = { stroke: C.mute, fontSize: 10.5, tickLine: false, axisLine: false, fontFamily: "var(--font-mono)" } as const;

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
  const rows = [["Messages/s", p.rate.toFixed(1)], ["Baseline", p.baseline === null ? "building" : p.baseline.toFixed(1)],
    ["Chatters", String(p.unique)], ["Score", p.score === null ? "not scored" : p.score.toFixed(0)]];
  return (
    <div className="rounded-md border border-line-strong bg-raised px-2.5 py-2 text-[11px] shadow-xl">
      <div className="num mb-1 font-medium">{clock(p.ts, timing)}</div>
      {rows.map(([label, value]) => <div key={label} className="flex justify-between gap-6"><span className="text-mute">{label}</span><span className="num">{value}</span></div>)}
    </div>
  );
}

export interface Marker { id: string; ts: number; from?: number; to?: number; rank?: number }

interface Props {
  points: Point[]; timing?: Timing; height?: number; markers?: Marker[]; selected?: string | null;
  onSelect?: (id: string) => void; threshold?: number | null; showScore?: boolean;
}

/** Message volume against its baseline, with detections overlaid; an optional score track below. */
export const Timeline = memo(function Timeline({ points, timing = "absolute", height = 220, markers = [], selected, onSelect, threshold, showScore }: Props) {
  const data = useMemo(() => withGaps(points), [points]);
  if (!data.length) return <Empty icon={Activity} title="No activity yet">The timeline fills in as chat is analyzed.</Empty>;
  const first = data[0].ts, last = data[data.length - 1].ts;
  const visible = markers.filter((m) => m.ts >= first && m.ts <= last);
  const x = <XAxis dataKey="ts" type="number" domain={[first, last]} allowDataOverflow tickFormatter={(t) => clock(t, timing)} minTickGap={56} {...axis} />;
  return (
    <figure>
      <figcaption className="mb-1 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-mute">
        <span className="flex items-center gap-1.5"><i className="h-0.5 w-3.5 bg-accent" />Messages per second</span>
        <span className="flex items-center gap-1.5"><i className="w-3.5 border-t border-dashed border-soft" />Baseline</span>
        {visible.length > 0 && <span className="flex items-center gap-1.5"><i className="h-3 w-px bg-ink" />Detection</span>}
      </figcaption>
      <ResponsiveContainer width="100%" height={height}>
        <ComposedChart data={data} margin={{ top: 16, right: 24, bottom: 0, left: -20 }} syncId="activity">
          <CartesianGrid stroke={C.grid} strokeOpacity={0.6} vertical={false} />
          {x}
          <YAxis {...axis} width={52} />
          <Tooltip content={<Hover timing={timing} />} cursor={{ stroke: C.mute, strokeDasharray: "2 3" }} isAnimationActive={false} />
          {visible.map((m) => m.from !== undefined && m.to !== undefined && (
            <ReferenceArea key={`a${m.id}`} x1={Math.max(first, m.from)} x2={Math.min(last, m.to)} fill={C.accent} fillOpacity={selected === m.id ? 0.22 : 0.08} stroke="none" />
          ))}
          <Area dataKey="rate" stroke={C.accent} strokeWidth={1.5} fill={C.accent} fillOpacity={0.1} dot={false} isAnimationActive={false} />
          <Line dataKey="baseline" stroke={C.soft} strokeOpacity={0.8} strokeWidth={1} strokeDasharray="3 3" dot={false} isAnimationActive={false} />
          {visible.map((m) => (
            <ReferenceLine key={m.id} x={m.ts} stroke={C.ink} strokeOpacity={selected === m.id ? 1 : 0.4} strokeWidth={selected === m.id ? 2 : 1}
              onClick={() => onSelect?.(m.id)} style={{ cursor: onSelect ? "pointer" : undefined }}
              label={m.rank ? { value: m.rank, position: "top", fill: selected === m.id ? C.ink : C.mute, fontSize: 10, cursor: "pointer", onClick: () => onSelect?.(m.id) } : undefined} />
          ))}
        </ComposedChart>
      </ResponsiveContainer>
      {showScore && (
        <>
          <p className="mt-2 mb-1 text-[11px] text-mute">Engagement score{threshold != null && <> · dashed: detection threshold <span className="num">{threshold.toFixed(0)}</span></>}</p>
          <ResponsiveContainer width="100%" height={72}>
            <ComposedChart data={data} margin={{ top: 4, right: 24, bottom: 0, left: -20 }} syncId="activity">
              <CartesianGrid stroke={C.grid} strokeOpacity={0.6} vertical={false} />
              {x}
              <YAxis domain={[0, 100]} ticks={[0, 50, 100]} {...axis} width={52} />
              <Tooltip content={() => null} cursor={{ stroke: C.mute, strokeDasharray: "2 3" }} />
              <Area dataKey="score" stroke={C.soft} strokeWidth={1.25} fill={C.soft} fillOpacity={0.1} dot={false} isAnimationActive={false} />
              {threshold != null && <ReferenceLine y={threshold} stroke={C.mute} strokeDasharray="3 3" />}
            </ComposedChart>
          </ResponsiveContainer>
        </>
      )}
    </figure>
  );
});

export const SIGNALS: [string, string][] = [
  ["velocity", "Chat velocity"], ["participation", "Participation"], ["emotes", "Emotes"],
  ["reactions", "Reactions"], ["persistence", "Persistence"],
];
