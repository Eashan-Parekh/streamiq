import { useEffect, useState, type ReactNode } from "react";
import { SIGNALS } from "../components/charts";
import { Page } from "../components/layout";
import { TwitchPanel } from "../components/TwitchPanel";
import { Banner, Button, cx, Input, Panel, Select, Skeleton, StatusDot } from "../components/ui";
import { useLive } from "../hooks/useLive";
import { useLoad } from "../hooks/useLoad";
import { savePreferences, usePreferences, type Sort } from "../hooks/usePreferences";
import { toast } from "../hooks/useToast";
import { api } from "../services/api";
import type { DetectionSettings, Weights } from "../types";

type NumberKey = Exclude<keyof DetectionSettings, "weights" | "sensitivity">;
interface Field { key: NumberKey; label: string; help: string; min: number; max: number }

const GROUPS: { title: string; fields: Field[] }[] = [
  { title: "Windows and baseline", fields: [
    { key: "window_seconds", label: "Window duration (s)", help: "Length of each rolling window.", min: 3, max: 120 },
    { key: "step_seconds", label: "Step (s)", help: "How often a window is evaluated.", min: 1, max: 30 },
    { key: "baseline_seconds", label: "Baseline duration (s)", help: "Recent history that defines normal.", min: 60, max: 3600 },
    { key: "min_history_seconds", label: "Minimum history (s)", help: "Nothing is scored before this.", min: 20, max: 1800 },
    { key: "recent_seconds", label: "Recent trend (s)", help: "Absorbs gradual growth. 0 is off.", min: 0, max: 600 },
    { key: "gap_reset_seconds", label: "Capture gap (s)", help: "Longer silence restarts the baseline.", min: 30, max: 3600 },
  ] },
  { title: "Candidates", fields: [
    { key: "context_before_seconds", label: "Lead-in before peak (s)", help: "Start of the clip interval.", min: 0, max: 600 },
    { key: "context_after_seconds", label: "Tail after peak (s)", help: "End of the clip interval.", min: 0, max: 600 },
    { key: "merge_gap_seconds", label: "Duplicate suppression (s)", help: "Closer spikes become one.", min: 0, max: 600 },
    { key: "persistence_full_seconds", label: "Full persistence (s)", help: "Elevated time for full marks.", min: 5, max: 600 },
    { key: "max_excerpts", label: "Chat excerpts", help: "Messages kept per candidate.", min: 1, max: 100 },
  ] },
  { title: "False-positive guards", fields: [
    { key: "min_messages", label: "Minimum messages", help: "Required per window.", min: 1, max: 10000 },
    { key: "min_unique_users", label: "Minimum chatters", help: "Required per window.", min: 1, max: 10000 },
    { key: "max_messages_per_user", label: "Per-person cap", help: "Messages per person that count.", min: 1, max: 100 },
    { key: "min_signals", label: "Signals required", help: "How many of four must fire.", min: 1, max: 4 },
  ] },
];
const SECTIONS = [["twitch", "Twitch connection"], ["sensitivity", "Detection sensitivity"], ["analysis", "Analysis configuration"], ["export", "Export preferences"], ["about", "Application"]];

function Section({ id, children }: { id: string; children: ReactNode }) {
  return <div id={id} className="scroll-mt-28 space-y-3 md:scroll-mt-20">{children}</div>;
}

function About() {
  const online = useLive((s) => s.online);
  const files = useLoad(api.files, []);
  return (
    <Panel title="Application">
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-5 gap-y-1.5 text-xs">
        <dt className="text-mute">Version</dt><dd className="num">{__APP_VERSION__}</dd>
        <dt className="text-mute">Backend</dt><dd><StatusDot state={online ? "connected" : "error"} label={online ? "Running on this Mac" : "Offline"} /></dd>
        <dt className="text-mute">Capture folder</dt><dd className="num break-all">{files.data?.directory ?? "—"}</dd>
        <dt className="text-mute">API reference</dt><dd><a className="text-accent hover:underline" href="/docs" target="_blank" rel="noreferrer">Open /docs</a></dd>
      </dl>
    </Panel>
  );
}

export function Settings() {
  const loaded = useLoad(api.settings, []);
  const capturing = useLive((s) => !!s.stats?.recording);
  const preferences = usePreferences();
  const [draft, setDraft] = useState<DetectionSettings | null>(null);
  const [saved, setSaved] = useState<DetectionSettings | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  useEffect(() => { if (loaded.data) { setDraft(loaded.data.settings); setSaved(loaded.data.settings); } }, [loaded.data]);
  const dirty = !!draft && JSON.stringify(draft) !== JSON.stringify(saved);
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const change = (patch: Partial<DetectionSettings>) => { setDraft((d) => d && { ...d, ...patch }); setError(null); };
  const save = async () => {
    setSaving(true);
    try {
      const result = await api.saveSettings(draft!);
      setDraft(result.settings); setSaved(result.settings); setError(null);
      toast(capturing ? "Saved. The running capture keeps its old settings." : "Settings saved.");
    } catch (e) { setError((e as Error).message); }
    setSaving(false);
  };
  const total = draft ? Object.values(draft.weights).reduce((a, b) => a + b, 0) : 0;

  return (
    <Page title="Settings" description="Detection settings are saved by the backend and apply to new analyses and captures."
      actions={draft && (
        <>
          {dirty && <span className="animate-fade text-xs text-warn">Unsaved changes</span>}
          <Button variant="ghost" onClick={() => change(loaded.data!.defaults)}>Restore defaults</Button>
          {dirty && <Button onClick={() => { setDraft(saved); setError(null); }}>Discard</Button>}
          <Button variant="primary" busy={saving} disabled={!dirty} onClick={() => void save()}>Save settings</Button>
        </>
      )}>
      {(loaded.error || error) && <Banner>{loaded.error || error}</Banner>}
      <div className="grid items-start gap-4 lg:grid-cols-[11rem_minmax(0,1fr)]">
        <nav aria-label="Settings sections" className="sticky top-16 max-lg:hidden">
          {SECTIONS.map(([id, label]) => (
            <a key={id} href={`#${id}`} onClick={(e) => { e.preventDefault(); document.getElementById(id)?.scrollIntoView({ behavior: "smooth" }); }}
              className="block rounded-md px-2.5 py-1.5 text-soft transition-colors hover:bg-raised hover:text-ink">{label}</a>
          ))}
        </nav>
        <div className="min-w-0 space-y-3">
          <Section id="twitch"><TwitchPanel /></Section>
          {!draft ? !loaded.error && <Panel flush><Skeleton rows={6} /></Panel> : (
            <>
              <Section id="sensitivity">
                <Panel title="Detection sensitivity">
                  <div className="flex items-center gap-4">
                    <input type="range" aria-label="Sensitivity" min={0} max={1} step={0.05} value={draft.sensitivity} className="flex-1" onChange={(e) => change({ sensitivity: Number(e.target.value) })} />
                    <span className="num w-12 text-right text-lg">{Math.round(draft.sensitivity * 100)}%</span>
                  </div>
                  <p className="mt-1.5 text-xs text-mute">A window needs a score of <span className="num text-ink">{Math.round(70 - 50 * draft.sensitivity)}</span> to open a candidate. Higher sensitivity finds more, weaker moments.</p>
                </Panel>
              </Section>
              <Section id="analysis">
                <Panel title="Scoring weights" aside="share of the score">
                  <div className="space-y-1">
                    {SIGNALS.map(([key, label]) => {
                      const weight = draft.weights[key as keyof Weights];
                      return (
                        <label key={key} className="grid grid-cols-[7rem_1fr_2.75rem] items-center gap-3 text-xs">
                          <span className="text-soft">{label}</span>
                          <input type="range" min={0} max={1} step={0.05} value={weight} onChange={(e) => change({ weights: { ...draft.weights, [key]: Number(e.target.value) } })} />
                          <span className="num text-right">{total ? Math.round((weight / total) * 100) : 0}%</span>
                        </label>
                      );
                    })}
                  </div>
                </Panel>
                {GROUPS.map((group) => (
                  <Panel key={group.title} title={group.title}>
                    <div className="grid gap-x-4 gap-y-3 sm:grid-cols-2 xl:grid-cols-3">
                      {group.fields.map((f) => {
                        const value = draft[f.key];
                        const invalid = Number.isNaN(value) || value < f.min || value > f.max;
                        return (
                          <label key={f.key} className="flex flex-col gap-1 text-xs">
                            <span className="font-medium">{f.label}</span>
                            <Input type="number" className={cx("num", invalid && "border-bad")} aria-invalid={invalid} min={f.min} max={f.max} step={1} value={Number.isNaN(value) ? "" : value}
                              onChange={(e) => change({ [f.key]: e.target.valueAsNumber } as Partial<DetectionSettings>)} />
                            <span className={invalid ? "text-bad" : "text-mute"}>{f.help} <span className="num">{f.min}–{f.max}</span></span>
                          </label>
                        );
                      })}
                    </div>
                  </Panel>
                ))}
              </Section>
            </>
          )}
          <Section id="export">
            <Panel title="Export preferences" aside="saved in this browser, applied immediately">
              <div className="flex flex-wrap gap-x-8 gap-y-3">
                <label className="flex flex-col gap-1 text-xs"><span className="font-medium">Default sort order</span>
                  <Select value={preferences.sort} onChange={(e) => savePreferences({ sort: e.target.value as Sort })}>
                    <option value="score">Highest score</option><option value="earliest">Earliest</option><option value="latest">Latest</option>
                  </Select>
                </label>
                <label className="flex flex-col gap-1 text-xs"><span className="font-medium">Default minimum score</span>
                  <span className="flex h-8 items-center gap-3"><input type="range" min={0} max={100} step={5} className="w-40" value={preferences.minScore} onChange={(e) => savePreferences({ minScore: Number(e.target.value) })} /><span className="num">{preferences.minScore}</span></span>
                </label>
              </div>
              <p className="mt-2 text-xs text-mute">Clip Candidates opens with these, and its CSV and JSON exports follow its sort and minimum score.</p>
            </Panel>
          </Section>
          <Section id="about"><About /></Section>
        </div>
      </div>
    </Page>
  );
}
