import { useEffect, useState } from "react";
import { SIGNALS } from "../components/charts";
import { TwitchPanel } from "../components/TwitchPanel";
import { Banner, Button, Card, inputClass, Page } from "../components/ui";
import { useLive } from "../hooks/useLive";
import { useLoad } from "../hooks/useLoad";
import { api } from "../services/api";
import type { DetectionSettings, Weights } from "../types";

type NumberKey = Exclude<keyof DetectionSettings, "weights" | "sensitivity">;
interface Field { key: NumberKey; label: string; help: string; min: number; max: number }

const GROUPS: { title: string; fields: Field[] }[] = [
  { title: "Windows and baseline", fields: [
    { key: "window_seconds", label: "Window duration (s)", help: "Length of each rolling window.", min: 3, max: 120 },
    { key: "step_seconds", label: "Step (s)", help: "How often a window is evaluated.", min: 1, max: 30 },
    { key: "baseline_seconds", label: "Baseline duration (s)", help: "Recent history that defines normal activity.", min: 60, max: 3600 },
    { key: "min_history_seconds", label: "Minimum history (s)", help: "Nothing is scored before this much chat.", min: 20, max: 1800 },
    { key: "recent_seconds", label: "Recent trend (s)", help: "Absorbs gradual growth. 0 turns it off.", min: 0, max: 600 },
    { key: "gap_reset_seconds", label: "Capture gap (s)", help: "Longer silence restarts the baseline in file analysis.", min: 30, max: 3600 },
  ] },
  { title: "Candidates", fields: [
    { key: "context_before_seconds", label: "Context before peak (s)", help: "Clip lead-in.", min: 0, max: 600 },
    { key: "context_after_seconds", label: "Context after peak (s)", help: "Clip tail.", min: 0, max: 600 },
    { key: "merge_gap_seconds", label: "Duplicate suppression (s)", help: "Spikes closer than this become one candidate.", min: 0, max: 600 },
    { key: "persistence_full_seconds", label: "Full persistence (s)", help: "Elevated time that earns the full persistence score.", min: 5, max: 600 },
    { key: "max_excerpts", label: "Chat excerpts", help: "Messages kept per candidate.", min: 1, max: 100 },
  ] },
  { title: "Guards against false positives", fields: [
    { key: "min_messages", label: "Minimum messages", help: "Per window.", min: 1, max: 10000 },
    { key: "min_unique_users", label: "Minimum chatters", help: "Per window.", min: 1, max: 10000 },
    { key: "max_messages_per_user", label: "Per-person cap", help: "Messages per person per window that count as activity.", min: 1, max: 100 },
    { key: "min_signals", label: "Signals required", help: "How many of velocity, participation, emotes, reactions must fire.", min: 1, max: 4 },
  ] },
];

export function Settings() {
  const loaded = useLoad(api.settings, []);
  const live = useLive();
  const [draft, setDraft] = useState<DetectionSettings | null>(null);
  const [message, setMessage] = useState<{ tone: "good" | "bad"; text: string } | null>(null);
  useEffect(() => { if (loaded.data) setDraft(loaded.data.settings); }, [loaded.data]);

  const change = (patch: Partial<DetectionSettings>) => { setDraft((d) => d && { ...d, ...patch }); setMessage(null); };
  const save = async () => {
    try {
      await api.saveSettings(draft!);
      setMessage({ tone: "good", text: live.stats?.capturing ? "Saved. The running capture keeps its settings; changes apply to the next capture or analysis." : "Saved. Applies to new analyses and captures." });
    } catch (e) { setMessage({ tone: "bad", text: (e as Error).message }); }
  };
  const total = draft ? Object.values(draft.weights).reduce((a, b) => a + b, 0) : 0;

  return (
    <Page title="Settings" subtitle="Detection settings are stored locally in the StreamIQ database."
      actions={draft && <><Button onClick={() => change(loaded.data!.defaults)}>Restore defaults</Button><Button variant="primary" onClick={() => void save()}>Save settings</Button></>}>
      {loaded.error && <Banner>{loaded.error}</Banner>}
      {message && <Banner tone={message.tone}>{message.text}</Banner>}
      {draft && (
        <>
          <div className="grid gap-4 lg:grid-cols-2">
            <Card title="Detection sensitivity">
              <label className="block">
                <span className="text-2xl font-semibold tabular-nums">{Math.round(draft.sensitivity * 100)}%</span>
                <input type="range" aria-label="Sensitivity" min={0} max={1} step={0.05} value={draft.sensitivity} className="mt-3 w-full"
                  onChange={(e) => change({ sensitivity: Number(e.target.value) })} />
              </label>
              <p className="mt-2 text-xs text-mute">A window needs a score of {Math.round(70 - 50 * draft.sensitivity)} to open a candidate. Higher sensitivity finds more, weaker moments.</p>
            </Card>
            <Card title="Scoring weights" aside="shares of the total">
              <div className="space-y-2">
                {SIGNALS.map(([key, label]) => {
                  const weight = draft.weights[key as keyof Weights];
                  return (
                    <label key={key} className="grid grid-cols-[7.5rem_1fr_3rem] items-center gap-3 text-xs">
                      <span className="text-soft">{label}</span>
                      <input type="range" min={0} max={1} step={0.05} value={weight} onChange={(e) => change({ weights: { ...draft.weights, [key]: Number(e.target.value) } })} />
                      <span className="text-right tabular-nums">{total ? Math.round((weight / total) * 100) : 0}%</span>
                    </label>
                  );
                })}
              </div>
            </Card>
          </div>
          {GROUPS.map((group) => (
            <Card key={group.title} title={group.title}>
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {group.fields.map((f) => (
                  <label key={f.key} className="flex flex-col gap-1 text-sm">
                    <span>{f.label}</span>
                    <input type="number" className={inputClass} min={f.min} max={f.max} step={1}
                      value={Number.isNaN(draft[f.key]) ? "" : draft[f.key]}
                      onChange={(e) => change({ [f.key]: e.target.valueAsNumber } as Partial<DetectionSettings>)} />
                    <span className="text-xs text-mute">{f.help} ({f.min}–{f.max})</span>
                  </label>
                ))}
              </div>
            </Card>
          ))}
        </>
      )}
      <TwitchPanel />
    </Page>
  );
}
