import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Banner, Button, Card, Empty, inputClass, Page, StatusDot } from "../components/ui";
import { useLoad } from "../hooks/useLoad";
import { api } from "../services/api";
import { clock, dateTime } from "../services/format";
import type { MonitorConfig } from "../types";

const DOT: Record<string, string> = { capturing: "connected", starting: "connecting", reconnecting: "reconnecting", error: "error", waiting: "connecting" };
const LABEL: Record<string, string> = { waiting: "live · waiting for a slot", unknown: "not checked yet" };

function Switch({ checked, onChange, label, help }: { checked: boolean; onChange: (v: boolean) => void; label: string; help: string }) {
  return (
    <label className="flex cursor-pointer items-start gap-3">
      <input type="checkbox" role="switch" checked={checked} onChange={(e) => onChange(e.target.checked)} className="mt-1 size-4 accent-accent" />
      <span><span className="block text-sm">{label}</span><span className="block text-xs text-mute">{help}</span></span>
    </label>
  );
}

export function AutoClips() {
  const status = useLoad(api.monitor, []);
  const clips = useLoad(api.clips, []);
  const [adding, setAdding] = useState("");
  const [threshold, setThreshold] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { reload: reloadStatus } = status;
  const { reload: reloadClips } = clips;
  const config = status.data?.config;

  useEffect(() => {
    const timer = setInterval(() => { void reloadStatus(); void reloadClips(); }, 3000);
    return () => clearInterval(timer);
  }, [reloadStatus, reloadClips]);

  const save = async (patch: Partial<MonitorConfig>) => {
    setBusy(true); setError(null);
    try { await api.saveMonitor({ ...config!, ...patch }); }
    catch (e) { setError((e as Error).message); setBusy(false); return false; }
    await reloadStatus();
    setBusy(false);
    return true;
  };
  const add = async (event: FormEvent) => {
    event.preventDefault();
    const names = adding.split(/[\s,]+/).filter(Boolean);
    if (names.length && (await save({ channels: [...config!.channels, ...names] }))) setAdding("");
  };
  const publishing = config?.enabled && config.auto_clip;

  return (
    <Page title="Auto clips" subtitle="Watches your streamers, captures every live one, and publishes strong moments as Twitch clips.">
      {(error || status.error || clips.error) && <Banner>{error || status.error || clips.error}</Banner>}
      {status.data?.error && <Banner tone="warn">{status.data.error}</Banner>}
      {config && (
        <>
          <Banner tone={publishing ? "warn" : "info"}>
            {publishing
              ? `Auto-publish is on: moments scoring ${config.clip_threshold} or higher become public clips under your Twitch account, without asking.`
              : "Auto-publish is off. Nothing is clipped automatically."}
          </Banner>
          <Card title="Controls">
            <div className="flex flex-wrap items-start gap-x-8 gap-y-4">
              <Switch checked={config.enabled} onChange={(enabled) => void save({ enabled })} label="Watch streamers" help="Capture chat from live channels in the list." />
              <Switch checked={config.auto_clip} onChange={(auto_clip) => void save({ auto_clip })} label="Auto-publish clips" help="No per-clip or daily limit." />
              <label className="flex flex-col gap-1 text-xs text-mute">Clip when score is at least
                <input type="number" min={0} max={100} className={`${inputClass} w-28`} value={threshold ?? config.clip_threshold}
                  onChange={(e) => setThreshold(e.target.valueAsNumber)}
                  onBlur={() => { if (threshold !== null && !Number.isNaN(threshold)) void save({ clip_threshold: threshold }).then(() => setThreshold(null)); else setThreshold(null); }}
                  onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()} />
              </label>
              <label className="flex flex-col gap-1 text-xs text-mute">Channels at once
                <select className={`${inputClass} w-28`} value={config.max_concurrent} onChange={(e) => void save({ max_concurrent: Number(e.target.value) })}>
                  {Array.from({ length: 15 }, (_, i) => i + 1).map((n) => <option key={n} value={n}>{n}</option>)}
                </select>
              </label>
            </div>
          </Card>

          <Card title="Streamers" aside={`${status.data!.active} of ${config.max_concurrent} slots in use${status.data!.checked_at ? ` · checked ${clock(status.data!.checked_at)}` : ""}`}>
            <form onSubmit={add} className="mb-3 flex gap-2">
              <input aria-label="Streamer names" className={`${inputClass} min-w-0 flex-1`} placeholder="Add channel names, separated by spaces or commas"
                value={adding} onChange={(e) => setAdding(e.target.value)} autoComplete="off" spellCheck={false} />
              <Button type="submit" variant="primary" disabled={busy || !adding.trim()}>Add</Button>
            </form>
            {status.data!.channels.length ? (
              <ul className="divide-y divide-line">
                {status.data!.channels.map((c, i) => (
                  <li key={c.channel} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-2 text-sm">
                    <span className="w-5 text-xs text-mute">{i + 1}</span>
                    <span className="w-40 truncate font-medium">{c.channel}</span>
                    <span className="min-w-0 flex-1"><StatusDot state={DOT[c.state] ?? "disconnected"} label={LABEL[c.state] ?? c.state} /></span>
                    <span className="order-last basis-full pl-9 text-xs text-mute empty:hidden">
                      {c.error ?? (c.message_count !== null
                        ? `${c.messages_per_second?.toFixed(1)} msg/s · ${c.activity} · score ${Math.round(c.score ?? 0)} · ${c.message_count} saved · ${c.candidate_count} moments`
                        : "")}
                    </span>
                    {c.analysis_id && <Link className="text-xs text-accent" to={`/candidates?analysis=${c.analysis_id}`}>Moments</Link>}
                    <Button variant="ghost" className="h-7 text-xs" disabled={busy || i === 0} onClick={() => {
                      const next = [...config.channels]; [next[i - 1], next[i]] = [next[i], next[i - 1]]; void save({ channels: next });
                    }} aria-label={`Raise priority of ${c.channel}`}>↑</Button>
                    <Button variant="ghost" className="h-7 text-xs" disabled={busy} onClick={() => void save({ channels: config.channels.filter((x) => x !== c.channel) })}>Remove</Button>
                  </li>
                ))}
              </ul>
            ) : <Empty title="No streamers yet">Add channel names. Live channels are checked every minute, highest in the list first.</Empty>}
          </Card>
        </>
      )}

      <Card title="Review list" aside={`${clips.data?.length ?? 0} clip attempts, newest first`}>
        {clips.data?.length ? (
          <ul className="divide-y divide-line">
            {clips.data.map((c) => (
              <li key={c.candidate_id} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-2.5 text-sm">
                <span className="w-8 font-semibold tabular-nums">{Math.round(c.score)}</span>
                <span className="w-36 truncate">{c.channel}</span>
                <span className="w-36 text-xs text-mute">{dateTime(c.peak)}</span>
                <span className="min-w-0 flex-1 truncate text-xs text-soft" title={c.reasons.join(" · ")}>{c.clip?.status === "failed" ? c.clip.error ?? "Twitch did not produce the clip." : c.reasons[0]}</span>
                <span className={`text-xs capitalize ${c.clip?.status === "failed" ? "text-bad" : "text-mute"}`}>{c.clip?.status}</span>
                {c.clip?.url && <a className="text-xs text-accent underline" href={c.clip.url} target="_blank" rel="noreferrer">Watch</a>}
                {c.clip?.edit_url && <a className="text-xs text-accent underline" href={c.clip.edit_url} target="_blank" rel="noreferrer">Edit on Twitch</a>}
                {c.analysis_id && <Link className="text-xs text-accent" to={`/candidates?analysis=${c.analysis_id}`}>Chat</Link>}
              </li>
            ))}
          </ul>
        ) : <Empty title="No clips yet">Clips appear here as they are created.</Empty>}
      </Card>
    </Page>
  );
}
