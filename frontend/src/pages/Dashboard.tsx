import { useState } from "react";
import { Link } from "react-router-dom";
import { CandidateCard } from "../components/CandidateCard";
import { RateChart } from "../components/charts";
import { Banner, buttonClass, Card, Empty, Page, Stat, StatusDot } from "../components/ui";
import { useLive } from "../hooks/useLive";
import { useLoad } from "../hooks/useLoad";
import { api } from "../services/api";
import { number } from "../services/format";

export function Dashboard() {
  const live = useLive();
  const stats = live.stats;
  const connected = !!stats && stats.state !== "disconnected";
  const recording = stats?.recording ?? null;
  // Reload the latest saved result when a recording ends.
  const latest = useLoad(() => api.candidates(), [stats?.recording?.session_id, stats?.state]);
  const analysis = latest.data?.analysis ?? null;
  const [open, setOpen] = useState<string | null>(null);

  const showLive = connected;
  const candidates = showLive && recording ? live.candidates : (latest.data?.candidates ?? []);
  const saved = recording ?? stats?.last_recording ?? null;

  return (
    <Page title="Dashboard" subtitle="Chat engagement and clip candidates, analyzed on this Mac."
      actions={<><Link className={buttonClass()} to="/analyzer">Analyze a chat log</Link><Link className={buttonClass("primary")} to="/live">Live capture</Link></>}>
      {latest.error && <Banner>{latest.error}</Banner>}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-3">
        <Stat label="Connection" value={<StatusDot state={stats?.state ?? "disconnected"} />} hint={recording ? "Capturing" : connected ? "Monitoring, not saving" : "Offline analysis is available"} />
        <Stat label={showLive ? "Active channel" : "Latest analyzed channel"} value={(showLive ? stats?.channel : analysis?.channel) ?? "—"} hint={showLive ? undefined : analysis?.source_name} />
        <Stat label={showLive ? "Messages captured" : "Messages analyzed"}
          value={number(showLive ? (saved?.message_count ?? 0) : (analysis?.summary.message_count ?? 0))}
          hint={showLive ? `${number(stats?.messages_seen ?? 0)} seen since connecting` : undefined} />
        <Stat label="Messages per second" value={showLive ? stats!.messages_per_second.toFixed(1) : "—"}
          hint={showLive && stats?.baseline_rate != null ? `baseline ${stats.baseline_rate.toFixed(1)}` : showLive ? stats?.activity : "live only"} />
        <Stat label={showLive ? "Unique chatters" : "Unique chatters (total)"}
          value={showLive ? number(stats!.unique_chatters_window) : number(analysis?.summary.unique_chatters ?? 0)}
          hint={showLive ? `last ${stats?.window_seconds ?? 10}s` : undefined} />
        <Stat label="Detected candidates" value={number(candidates.length)} hint={recording ? "this capture" : "latest analysis"} />
      </div>

      <Card title={showLive ? `Live activity · #${stats?.channel}` : "Activity · latest analysis"}
        aside={showLive ? stats?.activity : analysis?.source_name}>
        {showLive ? <RateChart points={live.chart} />
          : analysis ? <RateChart points={analysis.timeline} timing={analysis.timing} markers={candidates.map((c) => ({ id: c.candidate_id, ts: c.peak }))} />
          : <Empty title="Nothing analyzed yet">Upload a chat log in the Chat Analyzer, or connect to a channel in Live Capture.</Empty>}
      </Card>

      <Card title={showLive && recording ? "Recent candidates" : "Top candidates"}
        aside={!showLive && analysis ? <Link className="text-accent" to={`/candidates?analysis=${analysis.id}`}>View all →</Link> : undefined}>
        {candidates.length ? (
          <div className="space-y-2">
            {candidates.slice(0, 4).map((c) => (
              <CandidateCard key={c.candidate_id} candidate={c} open={open === c.candidate_id}
                onToggle={() => setOpen(open === c.candidate_id ? null : c.candidate_id)}
                sessionId={showLive && recording ? recording.session_id : analysis?.session_id} />
            ))}
          </div>
        ) : <Empty title="No candidates yet">{showLive && !recording ? "Start capture to save detected moments." : "Moments appear here when chat activity rises well above its baseline."}</Empty>}
      </Card>
    </Page>
  );
}
