import { Circle, Plug, Radio, Square, Unplug } from "lucide-react";
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { CandidateDetail, Drawer } from "../components/CandidateDetail";
import { DetectionRow } from "../components/candidates";
import { SIGNALS, Timeline } from "../components/charts";
import { ChatFeed } from "../components/ChatFeed";
import { Page } from "../components/layout";
import { TwitchPanel } from "../components/TwitchPanel";
import { Banner, Button, Empty, Panel, Stats, StatusDot } from "../components/ui";
import { useLive } from "../hooks/useLive";
import { useLoad } from "../hooks/useLoad";
import { toast } from "../hooks/useToast";
import { api } from "../services/api";
import { duration, number } from "../services/format";
import type { Candidate } from "../types";

function Elapsed({ since }: { since: number }) {
  const [now, setNow] = useState(Date.now() / 1000);
  useEffect(() => { const t = setInterval(() => setNow(Date.now() / 1000), 1000); return () => clearInterval(t); }, []);
  return <span className="num">{duration(Math.max(0, now - since))}</span>;
}

function Detections() {
  const candidates = useLive((s) => s.candidates);
  const recording = useLive((s) => s.stats?.recording ?? null);
  const saved = useLive((s) => s.stats?.last_recording ?? null);
  const [openId, setOpenId] = useState<string | null>(null);
  const analysisId = (recording ?? saved)?.analysis_id;
  const analysis = useLoad(async () => (openId && analysisId ? (await api.candidates(analysisId)).analysis : null), [openId, analysisId]);
  const open = useCallback((c: Candidate) => setOpenId(c.candidate_id), []);
  const close = useCallback(() => setOpenId(null), []);
  const selected = candidates.find((c) => c.candidate_id === openId);
  return (
    <Panel flush title="Detected moments" aside={analysisId && candidates.length > 0 && <Link className="text-accent hover:underline" to={`/candidates?analysis=${analysisId}`}>Open in Clip Candidates</Link>}>
      {candidates.length ? <ul className="max-h-80 divide-y divide-line overflow-y-auto">{candidates.map((c) => <DetectionRow key={c.candidate_id} candidate={c} onOpen={open} selected={c.candidate_id === openId} />)}</ul>
        : <Empty icon={Radio} title="No moments detected">{recording ? "Detections appear here while the capture runs." : "Start capture to detect and save moments."}</Empty>}
      {selected && <Drawer onClose={close}><CandidateDetail candidate={selected} analysis={analysis.data} onClose={close} /></Drawer>}
    </Panel>
  );
}

export function LiveCapture() {
  const online = useLive((s) => s.online);
  const stats = useLive((s) => s.stats);
  const liveError = useLive((s) => s.error);
  const chart = useLive((s) => s.chart);
  const candidates = useLive((s) => s.candidates);
  const state = stats?.state ?? "disconnected";
  const connected = state !== "disconnected" && state !== "error";
  const recording = stats?.recording ?? null;
  const [channel, setChannel] = useState(() => localStorage.getItem("streamiq.channel") ?? "");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const markers = useMemo(() => candidates.map((c) => ({ id: c.candidate_id, ts: c.peak, from: c.event_start, to: c.event_end })), [candidates]);

  useEffect(() => { if (stats?.channel) setChannel(stats.channel); }, [stats?.channel]);

  const act = async (action: "connect" | "start" | "stop" | "disconnect") => {
    setBusy(action); setError(null);
    try {
      await api.capture(action, channel.trim() || undefined);
      if (channel.trim()) localStorage.setItem("streamiq.channel", channel.trim());
      toast({ connect: "Connected to chat.", start: "Capture started.", stop: "Capture saved.", disconnect: "Disconnected." }[action]);
    } catch (e) { setError((e as Error).message); }
    setBusy(null);
  };
  const submit = (e: FormEvent) => { e.preventDefault(); if (channel.trim() && !connected) void act("connect"); };
  const saved = !recording ? stats?.last_recording : null;
  const live = connected && stats;
  const signals = live ? SIGNALS.filter(([key]) => key in stats.signals) : [];

  return (
    <Page wide title="Live Capture" description="Watch a channel's chat and save moments as they happen."
      actions={recording && <span className="flex items-center gap-2 text-xs"><Circle aria-hidden className="size-2 fill-bad text-bad" />Recording <Elapsed since={recording.started_at} /></span>}>
      <TwitchPanel hideWhenConnected />
      <form onSubmit={submit} className="flex flex-wrap items-center gap-2 rounded-lg border border-line bg-panel p-2">
        <div className="flex h-8 items-center rounded-md border border-line bg-bg transition-colors focus-within:border-accent">
          <span className="pl-2.5 text-mute">twitch.tv/</span>
          <input aria-label="Twitch channel" value={channel} onChange={(e) => setChannel(e.target.value)} disabled={connected} placeholder="channel" autoComplete="off" spellCheck={false}
            className="w-40 bg-transparent pr-2 pl-0.5 outline-none placeholder:text-mute disabled:text-soft" />
        </div>
        {state === "disconnected" || state === "error"
          ? <Button type="submit" icon={Plug} busy={busy === "connect"} disabled={!channel.trim() || !!busy}>Connect</Button>
          : <Button icon={Unplug} busy={busy === "disconnect"} disabled={!!busy} onClick={() => void act("disconnect")}>Disconnect</Button>}
        <span aria-hidden className="mx-1 h-5 w-px bg-line max-sm:hidden" />
        {recording
          ? <Button variant="danger" icon={Square} busy={busy === "stop"} disabled={!!busy} onClick={() => void act("stop")}>Stop capture</Button>
          : <Button variant="primary" icon={Circle} busy={busy === "start"} disabled={(!connected && !channel.trim()) || !!busy} onClick={() => void act("start")}>Start capture</Button>}
        <span className="ml-auto px-1.5 text-xs"><StatusDot state={state} /></span>
      </form>

      {!online && <Banner tone="warn">Live updates are disconnected from the backend. Reconnecting…</Banner>}
      {error && <Banner>{error}</Banner>}
      {liveError && liveError !== error && <Banner tone={state === "error" ? "bad" : "warn"}>{liveError}</Banner>}
      {live && stats.warmup_seconds_left != null && (
        <Banner tone="info">Building the baseline: detection starts {stats.warmup_seconds_left > 0 ? `in about ${duration(stats.warmup_seconds_left)}` : "shortly"}. Messages are shown{recording ? " and saved" : ""} meanwhile.</Banner>
      )}
      {saved && (
        <Banner tone="good" action={<Link className="text-xs whitespace-nowrap text-accent hover:underline" to={`/candidates?analysis=${saved.analysis_id}`}>Review session</Link>}>
          Saved <span className="num">{number(saved.message_count)}</span> messages and <span className="num">{saved.candidate_count}</span> candidate(s).
          <span className="num mt-0.5 block truncate text-[11px] text-mute" title={`${saved.jsonl_path}\n${saved.txt_path}`}>{saved.jsonl_path.split("/").pop()} and .txt in data/captures</span>
        </Banner>
      )}

      <Stats items={[
        { label: "Messages", value: stats && (recording ?? stats.last_recording) ? number((recording ?? stats.last_recording)!.message_count) : "—", hint: live ? `${number(stats.messages_seen)} seen · ${recording ? "saving" : "not saving"}` : stats?.last_recording ? "last capture" : undefined },
        { label: "Message rate", value: live ? `${stats.messages_per_second.toFixed(1)}/s` : "—", hint: live && stats.baseline_rate != null ? `baseline ${stats.baseline_rate.toFixed(1)}/s` : undefined },
        { label: "Unique chatters", value: live ? number(stats.unique_chatters_window) : "—", hint: live ? `last ${stats.window_seconds ?? 10}s` : undefined },
        { label: "Engagement score", value: live && stats.warmup_seconds_left == null ? Math.round(stats.score) : "—", hint: live ? `${stats.activity}${stats.threshold != null ? ` · threshold ${Math.round(stats.threshold)}` : ""}` : undefined },
      ]} />

      <div className="grid items-start gap-3 xl:grid-cols-[minmax(0,1fr)_24rem]">
        <div className="min-w-0 space-y-3">
          <Panel title="Activity" aside="last 10 minutes"><Timeline points={chart} height={200} markers={markers} showScore threshold={stats?.threshold} /></Panel>
          <Panel title="Current signals">
            {live && signals.length ? (
              <div className="grid gap-x-6 gap-y-3 sm:grid-cols-2">
                <dl className="space-y-1.5 text-xs">
                  {signals.map(([key, label]) => (
                    <div key={key} className="grid grid-cols-[6.5rem_1fr_2rem] items-center gap-2">
                      <dt className="text-soft">{label}</dt>
                      <div className="h-1 rounded-full bg-line"><div className="h-full rounded-full bg-accent transition-[width] duration-200" style={{ width: `${stats.signals[key]}%` }} /></div>
                      <dd className="num text-right">{stats.signals[key]}</dd>
                    </div>
                  ))}
                </dl>
                <dl className="space-y-1.5 text-xs">
                  <div><dt className="text-mute">Most shared emote</dt><dd className="truncate">{stats.top.emote ? `${stats.top.emote} · ${stats.top.emote_users} chatters` : "—"}</dd></div>
                  <div><dt className="text-mute">Most repeated phrase</dt><dd className="line-clamp-2 break-words">{stats.top.phrase ? `“${stats.top.phrase}” · ${stats.top.phrase_users} chatters` : "—"}</dd></div>
                  <div><dt className="text-mute">Reconnects · unreadable lines</dt><dd className="num">{stats.reconnects} · {stats.malformed}</dd></div>
                </dl>
              </div>
            ) : <p className="text-xs text-mute">{live ? "Signals appear once the baseline is ready." : "Connect to a channel to see live signals."}</p>}
          </Panel>
          <Detections />
        </div>
        <ChatFeed connected={connected} />
      </div>
    </Page>
  );
}
