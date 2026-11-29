import { FileUp, ListVideo, Radio, Zap } from "lucide-react";
import { useMemo } from "react";
import { Link, useNavigate } from "react-router-dom";
import { DetectionRow } from "../components/candidates";
import { Timeline } from "../components/charts";
import { Page } from "../components/layout";
import { Banner, buttonClass, Empty, Panel, Skeleton, Stats, StatusDot } from "../components/ui";
import { useLive } from "../hooks/useLive";
import { useLoad } from "../hooks/useLoad";
import { usePoll } from "../hooks/usePoll";
import { api } from "../services/api";
import { number } from "../services/format";
import type { Candidate } from "../types";

export function Dashboard() {
  const stats = useLive((s) => s.stats);
  const chart = useLive((s) => s.chart);
  const liveCandidates = useLive((s) => s.candidates);
  const revision = useLive((s) => s.revision);
  const connected = !!stats && stats.state !== "disconnected";
  const recording = stats?.recording ?? null;
  const latest = useLoad(() => api.candidates(null, "latest"), [recording?.session_id, stats?.state, revision]);
  const monitor = useLoad(api.monitor, []);
  usePoll(monitor.reload, 5000);
  const navigate = useNavigate();

  const analysis = latest.data?.analysis ?? null;
  const candidates = recording ? liveCandidates : (latest.data?.candidates ?? []);
  const markers = useMemo(
    () => (connected ? liveCandidates : (latest.data?.candidates ?? [])).map((c) => ({ id: c.candidate_id, ts: c.peak, from: c.event_start, to: c.event_end })),
    [connected, liveCandidates, latest.data]);
  const open = (c: Candidate) => navigate(`/candidates?${new URLSearchParams({
    ...(c.analysis_id || analysis ? { analysis: c.analysis_id ?? analysis!.id } : {}), candidate: c.candidate_id })}`);
  const watched = monitor.data?.channels ?? [];

  return (
    <Page title="Overview" description={connected ? `Monitoring #${stats.channel}${recording ? " and saving" : ", not saving"}` : analysis ? `Showing your latest analysis: ${analysis.source_name}` : "Chat engagement and clip candidates, analyzed on this Mac"}
      actions={<><Link className={buttonClass()} to="/analyzer"><FileUp aria-hidden className="size-3.5" />Analyze log</Link><Link className={buttonClass("primary")} to="/live"><Radio aria-hidden className="size-3.5" />Live capture</Link></>}>
      {latest.error && <Banner>{latest.error}</Banner>}
      <Stats items={[
        connected
          ? { label: "Messages captured", value: recording || stats.last_recording ? number((recording ?? stats.last_recording)!.message_count) : "—", hint: `${number(stats.messages_seen)} seen since connecting` }
          : { label: "Messages analyzed", value: analysis ? number(analysis.summary.message_count) : "—", hint: analysis ? "latest analysis" : undefined },
        { label: "Message velocity", value: connected ? `${stats.messages_per_second.toFixed(1)}/s` : "—", hint: connected ? (stats.baseline_rate != null ? `baseline ${stats.baseline_rate.toFixed(1)}/s` : stats.activity) : "needs a live connection" },
        connected
          ? { label: "Unique chatters", value: number(stats.unique_chatters_window), hint: `last ${stats.window_seconds ?? 10}s` }
          : { label: "Unique chatters", value: analysis ? number(analysis.summary.unique_chatters) : "—", hint: analysis ? "whole session" : undefined },
        { label: "Detected candidates", value: analysis || recording ? number(candidates.length) : "—", hint: recording ? "this capture" : analysis ? "latest analysis" : undefined },
      ]} />

      <Panel title={connected ? `Live activity · #${stats.channel}` : "Activity"} aside={connected ? <StatusDot state={stats.state} label={stats.activity} /> : analysis?.channel}>
        {connected ? <Timeline points={chart} height={240} markers={markers} />
          : latest.loading && !latest.data ? <Skeleton rows={5} />
          : analysis ? <Timeline points={analysis.timeline} timing={analysis.timing} height={240} markers={markers} onSelect={(id) => navigate(`/candidates?analysis=${analysis.id}&candidate=${id}`)} />
          : <Empty icon={FileUp} title="Nothing analyzed yet">Upload a chat log in Chat Analyzer, or connect to a channel in Live Capture.</Empty>}
      </Panel>

      <div className="grid items-start gap-3 lg:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)]">
        <Panel flush title="Recent detections" aside={(recording?.analysis_id ?? analysis?.id) && <Link className="text-accent hover:underline" to={`/candidates?analysis=${recording?.analysis_id ?? analysis!.id}`}>View all</Link>}>
          {candidates.length ? <ul className="divide-y divide-line">{candidates.slice(0, 6).map((c) => <DetectionRow key={c.candidate_id} candidate={c} onOpen={open} />)}</ul>
            : <Empty icon={ListVideo} title="No detections yet">{connected && !recording ? "Start capture to save detected moments." : "Moments appear when chat rises well above its baseline."}</Empty>}
        </Panel>
        <Panel flush title="Watched channels" aside={monitor.data && <Link className="text-accent hover:underline" to="/auto">Manage</Link>}>
          {monitor.error ? <div className="p-3"><Banner>{monitor.error}</Banner></div> : watched.length ? (
            <>
              <ul className="divide-y divide-line">
                {watched.slice(0, 8).map((c) => (
                  <li key={c.channel} className="flex items-center justify-between gap-3 px-3.5 py-2 text-xs">
                    <span className="min-w-0 truncate font-medium">{c.channel}</span>
                    <span className="flex items-center gap-3 text-soft">{c.messages_per_second !== null && <span className="num">{c.messages_per_second.toFixed(1)}/s</span>}<StatusDot state={c.state} /></span>
                  </li>
                ))}
              </ul>
              <p className="border-t border-line px-3.5 py-2 text-[11px] text-mute">
                {monitor.data!.config.enabled && monitor.data!.config.auto_clip ? `Auto-publish on at score ${monitor.data!.config.clip_threshold}+` : "Auto-publish off"}{watched.length > 8 && ` · ${watched.length - 8} more`}
              </p>
            </>
          ) : <Empty icon={Zap} title="No watched channels">Add streamers in Auto Clips to monitor several at once.</Empty>}
        </Panel>
      </div>
    </Page>
  );
}
