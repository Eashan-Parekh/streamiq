import { ArrowUp, Plus, Scissors, Trash2, Users } from "lucide-react";
import { useCallback, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Score } from "../components/candidates";
import { ClipLink } from "../components/ClipButton";
import { Page } from "../components/layout";
import { Badge, Banner, Button, Empty, Input, Panel, Select, Skeleton, StatusDot, Switch } from "../components/ui";
import { useLoad } from "../hooks/useLoad";
import { usePoll } from "../hooks/usePoll";
import { api } from "../services/api";
import { clock, dateTime, number } from "../services/format";
import type { MonitorConfig } from "../types";

const LABEL: Record<string, string> = { waiting: "Live, waiting for a slot", unknown: "Not checked yet" };

export function AutoClips() {
  const status = useLoad(api.monitor, []);
  const clips = useLoad(api.clips, []);
  const [adding, setAdding] = useState("");
  const [threshold, setThreshold] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { reload: reloadStatus } = status;
  const { reload: reloadClips } = clips;
  const refresh = useCallback(() => Promise.all([reloadStatus(), reloadClips()]), [reloadStatus, reloadClips]);
  usePoll(refresh, 3000);
  const config = status.data?.config;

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
  const commitThreshold = async () => {
    if (threshold !== null && !Number.isNaN(threshold) && threshold !== config!.clip_threshold) await save({ clip_threshold: threshold });
    setThreshold(null);
  };
  const publishing = config?.enabled && config.auto_clip;

  return (
    <Page title="Auto Clips" description="Watch your streamers, capture every live one, and publish strong moments as Twitch clips.">
      {(error || status.error || clips.error) && <Banner>{error || status.error || clips.error}</Banner>}
      {status.data?.error && <Banner tone="warn">{status.data.error}</Banner>}
      {!config ? !status.error && <Panel flush><Skeleton /></Panel> : (
        <>
          <Banner tone={publishing ? "warn" : "info"}>
            {publishing ? <>Auto-publish is on: moments scoring <span className="num">{config.clip_threshold}</span> or higher become <b>public clips under your Twitch account</b>, without asking.</>
              : "Auto-publish is off. Nothing is clipped automatically."}
          </Banner>
          <Panel title="Controls">
            <div className="flex flex-wrap items-start gap-x-8 gap-y-4">
              <Switch checked={config.enabled} onChange={(enabled) => void save({ enabled })} label="Watch streamers" help="Capture chat from live channels in the list." />
              <Switch checked={config.auto_clip} onChange={(auto_clip) => void save({ auto_clip })} label="Auto-publish clips" help="No per-clip or daily limit." />
              <label className="flex flex-col gap-1 text-xs text-mute">Clip at score
                <Input type="number" min={0} max={100} className="num w-20" value={threshold ?? config.clip_threshold} onChange={(e) => setThreshold(e.target.valueAsNumber)}
                  onBlur={() => void commitThreshold()} onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()} />
              </label>
              <label className="flex flex-col gap-1 text-xs text-mute">Channels at once
                <Select className="w-20" value={config.max_concurrent} onChange={(e) => void save({ max_concurrent: Number(e.target.value) })}>
                  {Array.from({ length: 15 }, (_, i) => i + 1).map((n) => <option key={n} value={n}>{n}</option>)}
                </Select>
              </label>
            </div>
          </Panel>

          <Panel flush title="Streamers" aside={<span className="num">{status.data!.active}/{config.max_concurrent} slots{status.data!.checked_at ? ` · checked ${clock(status.data!.checked_at)}` : ""}</span>}>
            <form onSubmit={add} className="flex gap-2 border-b border-line p-2.5">
              <Input aria-label="Streamer names" className="min-w-0 flex-1" placeholder="Add channel names, separated by spaces or commas" value={adding} onChange={(e) => setAdding(e.target.value)} />
              <Button type="submit" variant="primary" icon={Plus} disabled={busy || !adding.trim()}>Add</Button>
            </form>
            {status.data!.channels.length ? (
              <ul className="divide-y divide-line">
                {status.data!.channels.map((c, i) => (
                  <li key={c.channel} className="grid grid-cols-[1.5rem_minmax(0,1fr)_auto] items-center gap-x-3 px-3.5 py-1.5 transition-colors hover:bg-raised/50 md:grid-cols-[1.5rem_10rem_12rem_minmax(0,1fr)_auto]">
                    <span className="num text-[11px] text-mute">{i + 1}</span>
                    <span className="truncate font-medium">{c.channel}</span>
                    <span className="text-xs max-md:col-start-2 max-md:row-start-2"><StatusDot state={c.state} label={LABEL[c.state]} /></span>
                    <span className="num truncate text-[11px] text-mute max-md:col-start-2 max-md:row-start-3 max-md:empty:hidden" title={c.error ?? undefined}>
                      {c.error ?? (c.message_count !== null ? `${c.messages_per_second?.toFixed(1)}/s · ${c.activity} · score ${Math.round(c.score ?? 0)} · ${number(c.message_count)} saved · ${c.candidate_count} moments` : "")}
                    </span>
                    <span className="flex items-center gap-1 max-md:col-start-3 max-md:row-start-1">
                      {c.analysis_id && <Link className="mr-1 text-xs text-accent hover:underline" to={`/candidates?analysis=${c.analysis_id}`}>Moments</Link>}
                      <Button size="sm" variant="ghost" icon={ArrowUp} disabled={busy || i === 0} aria-label={`Raise priority of ${c.channel}`} title="Raise priority"
                        onClick={() => { const next = [...config.channels]; [next[i - 1], next[i]] = [next[i], next[i - 1]]; void save({ channels: next }); }} />
                      <Button size="sm" variant="ghost" icon={Trash2} disabled={busy} aria-label={`Remove ${c.channel}`} title="Remove" onClick={() => void save({ channels: config.channels.filter((x) => x !== c.channel) })} />
                    </span>
                  </li>
                ))}
              </ul>
            ) : <Empty icon={Users} title="No streamers yet">Add channel names. Live status is checked every minute; higher entries get free slots first.</Empty>}
          </Panel>
        </>
      )}

      <Panel flush title="Review list" aside={clips.data && <span className="num">{clips.data.length} attempts</span>}>
        {clips.data?.length ? (
          <ul className="divide-y divide-line">
            {clips.data.map((c) => (
              <li key={c.candidate_id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-3.5 py-2">
                <Score value={c.score} />
                <span className="min-w-0 flex-1 basis-60">
                  <span className="block truncate font-medium">{c.clip?.title ?? c.channel}</span>
                  <span className="block truncate text-xs text-mute" title={c.reasons.join(" · ")}><span className="num">{c.channel} · {dateTime(c.peak)}</span> · {c.clip?.status === "failed" ? c.clip.error ?? "Twitch did not produce the clip." : c.reasons[0]}</span>
                </span>
                <Badge tone={c.clip?.status === "ready" ? "good" : c.clip?.status === "failed" ? "bad" : "warn"}>{c.clip?.status}</Badge>
                <span className="flex gap-3 text-xs">
                  <ClipLink href={c.clip?.url ?? null}>Watch</ClipLink><ClipLink href={c.clip?.edit_url ?? null}>Edit</ClipLink>
                  {c.analysis_id && <Link className="text-accent hover:underline" to={`/candidates?analysis=${c.analysis_id}&candidate=${c.candidate_id}`}>Details</Link>}
                </span>
              </li>
            ))}
          </ul>
        ) : clips.loading && !clips.data ? <Skeleton rows={3} /> : <Empty icon={Scissors} title="No clips yet">Clip attempts appear here with their links, or the reason they failed.</Empty>}
      </Panel>
    </Page>
  );
}
