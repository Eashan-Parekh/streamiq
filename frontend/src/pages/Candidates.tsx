import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { CandidateCard } from "../components/CandidateCard";
import { RateChart, ScoreChart } from "../components/charts";
import { Banner, Button, buttonClass, Card, Empty, inputClass, Page, Progress } from "../components/ui";
import { useLive } from "../hooks/useLive";
import { useLoad } from "../hooks/useLoad";
import { api, waitForJob } from "../services/api";
import { duration, number } from "../services/format";

export function Candidates() {
  const live = useLive();
  const [params, setParams] = useSearchParams();
  const wanted = params.get("analysis");
  const [sort, setSort] = useState("score");
  const [minScore, setMinScore] = useState(0);
  const [open, setOpen] = useState<string | null>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const [runError, setRunError] = useState<string | null>(null);

  const sessions = useLoad(api.sessions, [wanted, live.stats?.recording?.session_id]);
  const result = useLoad(() => api.candidates(wanted, sort, minScore), [wanted, sort, minScore]);
  const analysis = result.data?.analysis ?? null;
  const rows = result.data?.candidates ?? [];

  // A live analysis keeps changing; refresh when its candidates do.
  const liveVersion = live.stats?.recording?.analysis_id === analysis?.id ? JSON.stringify(live.candidates.map((c) => [c.candidate_id, c.score, c.final, c.clip?.status])) : "";
  const { reload } = result;
  useEffect(() => { if (liveVersion) void reload(); }, [liveVersion, reload]);

  // Rank is always by score, whatever order the list is shown in.
  const rank = new Map([...rows].sort((a, b) => b.score - a.score).map((c, i) => [c.candidate_id, i + 1]));
  const session = sessions.data?.find((s) => s.id === analysis?.session_id);
  const capturing = live.stats?.recording?.session_id === analysis?.session_id && !!live.stats?.recording;

  const rerun = async () => {
    setRunError(null); setProgress(0);
    try {
      const id = await waitForJob(await api.run(analysis!.session_id), setProgress);
      setParams({ analysis: id });
      await sessions.reload();
    } catch (e) { setRunError((e as Error).message); }
    setProgress(null);
  };

  return (
    <Page title="Clip candidates" subtitle="Scores estimate chat engagement relative to recent activity. They do not measure entertainment value."
      actions={analysis && (
        <>
          <a className={buttonClass()} href={api.exportUrl("json", analysis.id, sort, minScore)} download>Export JSON</a>
          <a className={buttonClass()} href={api.exportUrl("csv", analysis.id, sort, minScore)} download>Export CSV</a>
        </>
      )}>
      {(result.error || runError || sessions.error) && <Banner>{result.error || runError || sessions.error}</Banner>}
      <Card>
        <div className="flex flex-wrap items-end gap-4">
          <label className="flex min-w-60 flex-1 flex-col gap-1 text-xs text-mute">Session
            <select className={inputClass} value={analysis?.session_id ?? ""}
              onChange={(e) => { const s = sessions.data?.find((x) => x.id === e.target.value); if (s?.latest_analysis_id) setParams({ analysis: s.latest_analysis_id }); }}>
              {!analysis && <option value="">No analyses yet</option>}
              {sessions.data?.filter((s) => s.latest_analysis_id).map((s) => (
                <option key={s.id} value={s.id}>
                  {s.channel ?? "unknown"} · {s.kind === "live" ? "live capture" : "import"} · {s.source_name} · {s.candidate_count} candidates
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs text-mute">Sort by
            <select className={inputClass} value={sort} onChange={(e) => setSort(e.target.value)}>
              <option value="score">Highest score</option><option value="earliest">Earliest</option><option value="latest">Latest</option>
            </select>
          </label>
          <label className="flex w-48 flex-col gap-1 text-xs text-mute">Minimum score: {minScore}
            <input type="range" min={0} max={100} step={5} value={minScore} onChange={(e) => setMinScore(Number(e.target.value))} className="h-9" />
          </label>
          <Button disabled={!analysis || capturing || progress !== null || session?.message_count === 0} onClick={() => void rerun()}>
            Re-run with current settings
          </Button>
        </div>
        {progress !== null && <div className="mt-3"><Progress label="Analyzing" value={progress} /></div>}
      </Card>

      {analysis && (
        <>
          <Card title="Timeline" aside={`${number(analysis.summary.message_count)} messages · ${duration(analysis.summary.span_seconds)} · ${duration(analysis.summary.scored_seconds)} scored · ${analysis.source}`}>
            <RateChart points={analysis.timeline} timing={analysis.timing} selected={open} onSelect={setOpen}
              markers={rows.map((c) => ({ id: c.candidate_id, ts: c.peak, rank: rank.get(c.candidate_id) }))} />
            <div className="mt-4"><ScoreChart points={analysis.timeline} timing={analysis.timing} threshold={analysis.summary.threshold} /></div>
          </Card>
          {analysis.summary.warnings.map((w) => <Banner key={w} tone="info">{w}</Banner>)}
        </>
      )}

      <div className="space-y-2">
        {rows.map((c) => (
          <CandidateCard key={c.candidate_id} candidate={c} rank={rank.get(c.candidate_id)} sessionId={analysis?.session_id}
            open={open === c.candidate_id} onToggle={() => setOpen(open === c.candidate_id ? null : c.candidate_id)} />
        ))}
      </div>
      {!result.loading && !rows.length && (
        <Card>
          <Empty title={!analysis ? "Nothing analyzed yet" : minScore > 0 ? "No candidates at this score" : "No candidates detected"}>
            {!analysis ? "Upload a chat log in the Chat Analyzer first."
              : minScore > 0 ? "Lower the minimum score."
              : "Chat never rose far enough above its baseline. Try a higher sensitivity in Settings, then re-run."}
          </Empty>
        </Card>
      )}
    </Page>
  );
}
