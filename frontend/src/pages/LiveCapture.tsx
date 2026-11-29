import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { CandidateCard } from "../components/CandidateCard";
import { Breakdown, RateChart, ScoreChart, SIGNALS } from "../components/charts";
import { TwitchPanel } from "../components/TwitchPanel";
import { Banner, Button, buttonClass, Card, Empty, inputClass, Page, Stat, StatusDot } from "../components/ui";
import { useLive } from "../hooks/useLive";
import { api } from "../services/api";
import { clock, duration, number } from "../services/format";

function Feed() {
  const { messages } = useLive();
  const box = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);
  const [paused, setPaused] = useState(false);
  useEffect(() => {
    if (pinned.current && box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [messages]);
  return (
    <Card title="Live chat" aside={paused ? "Scroll to the bottom to follow" : `latest ${messages.length}`}>
      <div ref={box} className="h-96 overflow-y-auto rounded-lg border border-line bg-bg p-2 text-[13px] leading-relaxed"
        onScroll={(e) => {
          const el = e.currentTarget;
          pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
          setPaused(!pinned.current);
        }}>
        {messages.length === 0 ? <Empty title="No messages yet">Connect to a live channel. Quiet or offline channels may send nothing.</Empty>
          : messages.map((m, i) => (
            <div key={m.id ?? `${m.ts}-${i}`} className="flex gap-2 px-1">
              <span className="shrink-0 font-mono text-[11px] leading-5 text-mute">{clock(m.ts)}</span>
              <span className="min-w-0 break-words">
                <span className="font-medium" style={{ color: m.color ? `color-mix(in srgb, ${m.color} 65%, white)` : "var(--color-accent)" }}>{m.username}</span>{" "}
                <span className="text-soft">{m.text}</span>
              </span>
            </div>
          ))}
      </div>
    </Card>
  );
}

export function LiveCapture() {
  const live = useLive();
  const stats = live.stats;
  const state = stats?.state ?? "disconnected";
  const connected = state !== "disconnected" && state !== "error";
  const recording = stats?.recording ?? null;
  const [channel, setChannel] = useState(() => localStorage.getItem("streamiq.channel") ?? "");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [now, setNow] = useState(Date.now() / 1000);

  useEffect(() => { if (stats?.channel) setChannel(stats.channel); }, [stats?.channel]);
  useEffect(() => { const t = setInterval(() => setNow(Date.now() / 1000), 1000); return () => clearInterval(t); }, []);

  const act = async (action: "connect" | "start" | "stop" | "disconnect") => {
    setBusy(action); setError(null);
    try {
      await api.capture(action, channel.trim() || undefined);
      if (channel.trim()) localStorage.setItem("streamiq.channel", channel.trim());
    } catch (e) { setError((e as Error).message); }
    setBusy(null);
  };
  const submit = (e: FormEvent) => { e.preventDefault(); if (channel.trim() && !connected) void act("connect"); };
  const saved = !recording ? stats?.last_recording : null;

  return (
    <Page title="Live capture" subtitle="Connect to a Twitch channel, watch activity, and save moments as they happen.">
      <TwitchPanel hideWhenConnected />
      <Card>
        <form onSubmit={submit} className="flex flex-wrap items-center gap-2">
          <label htmlFor="channel" className="sr-only">Twitch channel</label>
          <div className="flex items-center rounded-lg border border-line-strong bg-bg focus-within:border-accent">
            <span className="pl-3 text-sm text-mute">twitch.tv/</span>
            <input id="channel" value={channel} onChange={(e) => setChannel(e.target.value)} disabled={connected} placeholder="channel"
              autoComplete="off" spellCheck={false} className={`${inputClass} w-44 border-0 bg-transparent pl-0.5`} />
          </div>
          <Button type="submit" disabled={connected || !channel.trim() || !!busy}>{busy === "connect" ? "Connecting…" : "Connect"}</Button>
          <Button variant="primary" disabled={!!recording || (!connected && !channel.trim()) || !!busy} onClick={() => void act("start")}>
            {busy === "start" ? "Starting…" : "Start capture"}
          </Button>
          <Button variant="danger" disabled={!recording || !!busy} onClick={() => void act("stop")}>Stop capture</Button>
          <Button variant="ghost" disabled={state === "disconnected" || !!busy} onClick={() => void act("disconnect")}>Disconnect</Button>
          <div className="ml-auto flex items-center gap-4">
            {recording && <span className="text-sm text-bad">● Recording {duration(now - recording.started_at)}</span>}
            <StatusDot state={state} />
          </div>
        </form>
      </Card>
      {!live.online && <Banner tone="warn">Live updates are disconnected from the backend. Reconnecting…</Banner>}
      {error && <Banner>{error}</Banner>}
      {live.error && live.error !== error && <Banner tone={state === "error" ? "bad" : "warn"}>{live.error}</Banner>}
      {stats?.warmup_seconds_left != null && connected && (
        <Banner tone="info">
          Building the activity baseline: detection starts {stats.warmup_seconds_left > 0 ? `in about ${duration(stats.warmup_seconds_left)}` : "shortly"}. Messages are shown{recording ? " and saved" : ""} meanwhile.
        </Banner>
      )}
      {saved && (
        <Banner tone="good">
          Saved {number(saved.message_count)} messages and {saved.candidate_count} candidate(s).{" "}
          <Link className="text-accent underline" to={`/candidates?analysis=${saved.analysis_id}`}>Review the session</Link>
          <div className="mt-1 break-all font-mono text-xs text-mute">{saved.jsonl_path}<br />{saved.txt_path}</div>
        </Banner>
      )}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Message rate" value={`${(stats?.messages_per_second ?? 0).toFixed(1)}/s`} hint={stats?.baseline_rate != null ? `baseline ${stats.baseline_rate.toFixed(1)}/s` : undefined} />
        <Stat label="Unique chatters" value={number(stats?.unique_chatters_window ?? 0)} hint={`last ${stats?.window_seconds ?? 10}s`} />
        <Stat label="Activity level" value={<span className="capitalize">{stats?.activity ?? "idle"}</span>} hint={`score ${Math.round(stats?.score ?? 0)}${stats?.threshold != null ? ` / threshold ${Math.round(stats.threshold)}` : ""}`} />
        <Stat label="Messages" value={number((recording ?? stats?.last_recording)?.message_count ?? 0)} hint={`captured · ${number(stats?.messages_seen ?? 0)} seen`} />
      </div>

      <Card title="Message rate" aside="last 10 minutes">
        <RateChart points={live.chart} markers={live.candidates.map((c) => ({ id: c.candidate_id, ts: c.peak }))} selected={open} onSelect={setOpen} />
        <div className="mt-4"><ScoreChart points={live.chart} threshold={stats?.threshold} /></div>
      </Card>

      <div className="grid gap-4 lg:grid-cols-[1.4fr_1fr]">
        <Feed />
        <Card title="Current signals">
          {stats && Object.keys(stats.signals).length ? (
            <>
              <Breakdown scores={Object.fromEntries(SIGNALS.filter(([k]) => k in stats.signals).map(([k]) => [k, stats.signals[k]]))} />
              <dl className="mt-5 space-y-2 text-xs">
                <div><dt className="text-mute">Most shared emote</dt><dd>{stats.top.emote ? `${stats.top.emote} · ${stats.top.emote_users} chatters` : "—"}</dd></div>
                <div><dt className="text-mute">Most repeated phrase</dt><dd className="break-words">{stats.top.phrase ? `“${stats.top.phrase}” · ${stats.top.phrase_users} chatters` : "—"}</dd></div>
                <div><dt className="text-mute">Reconnects · unreadable lines</dt><dd>{stats.reconnects} · {stats.malformed}</dd></div>
              </dl>
            </>
          ) : <Empty title="No signals yet">Signals appear once the baseline is ready.</Empty>}
        </Card>
      </div>

      <Card title="Detected moments" aside={recording ? <Link className={buttonClass("ghost")} to={`/candidates?analysis=${recording.analysis_id}`}>Open in Candidates</Link> : undefined}>
        {live.candidates.length ? (
          <div className="space-y-2">
            {live.candidates.map((c) => (
              <CandidateCard key={c.candidate_id} candidate={c} open={open === c.candidate_id}
                onToggle={() => setOpen(open === c.candidate_id ? null : c.candidate_id)}
                sessionId={(recording ?? stats?.last_recording)?.session_id} />
            ))}
          </div>
        ) : <Empty title="No moments detected">{recording ? "Detections appear here while the capture runs." : "Start capture to detect and save moments."}</Empty>}
      </Card>
    </Page>
  );
}
