import { Download, ListVideo, RefreshCw, Search } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { CandidateDetail, Drawer } from "../components/CandidateDetail";
import { ClipBadge, Score } from "../components/candidates";
import { Timeline } from "../components/charts";
import { Page } from "../components/layout";
import { Badge, Banner, Button, buttonClass, cx, Empty, Input, Panel, Progress, Select, Skeleton } from "../components/ui";
import { useLive } from "../hooks/useLive";
import { useLoad } from "../hooks/useLoad";
import { useMedia } from "../hooks/useMedia";
import { usePreferences, type Sort } from "../hooks/usePreferences";
import { toast } from "../hooks/useToast";
import { api, waitForJob } from "../services/api";
import { matches, TIERS, tierOf, type Tier } from "../services/candidates";
import { clock, duration, number } from "../services/format";

const COLUMNS = "grid grid-cols-[1.75rem_2.5rem_minmax(0,1fr)] items-center gap-x-3 sm:grid-cols-[1.75rem_2.5rem_8.5rem_4rem_4rem_minmax(0,1fr)]";

export function Candidates() {
  const [params, setParams] = useSearchParams();
  const wanted = params.get("analysis");
  const selectedId = params.get("candidate");
  const preferences = usePreferences();
  const [sort, setSort] = useState<Sort>(preferences.sort);
  const [minScore, setMinScore] = useState(preferences.minScore);
  const [applied, setApplied] = useState(preferences.minScore); // debounced
  const [tier, setTier] = useState<Tier | "all">("all");
  const [query, setQuery] = useState("");
  const [progress, setProgress] = useState<number | null>(null);
  const [runError, setRunError] = useState<string | null>(null);
  const wide = useMedia("(min-width: 1280px)");

  const recordingId = useLive((s) => s.stats?.recording?.session_id ?? null);
  const revision = useLive((s) => s.revision);
  const sessions = useLoad(api.sessions, [wanted, recordingId]);
  const result = useLoad(() => api.candidates(wanted, sort, applied), [wanted, sort, applied]);
  const analysis = result.data?.analysis ?? null;
  const all = useMemo(() => result.data?.candidates ?? [], [result.data]);

  useEffect(() => { const t = setTimeout(() => setApplied(minScore), 250); return () => clearTimeout(t); }, [minScore]);
  // Live analyses keep changing; refresh when a detection or clip arrives.
  const isLive = analysis?.source === "live";
  const { reload } = result;
  useEffect(() => { if (revision && isLive) void reload(); }, [revision, isLive, reload]);

  // Rank is always by score, whatever order the list is shown in.
  const rank = useMemo(() => new Map([...all].sort((a, b) => b.score - a.score).map((c, i) => [c.candidate_id, i + 1])), [all]);
  const rows = useMemo(() => all.filter((c) => (tier === "all" || tierOf(c.score) === tier) && matches(c, query)), [all, tier, query]);
  const selected = rows.find((c) => c.candidate_id === selectedId) ?? (wide ? rows[0] : undefined) ?? null;
  const markers = useMemo(() => rows.map((c) => ({ id: c.candidate_id, ts: c.peak, from: c.event_start, to: c.event_end, rank: rank.get(c.candidate_id) })), [rows, rank]);

  const select = useCallback((id: string | null) => {
    setParams((current) => {
      const next = new URLSearchParams(current);
      if (id) next.set("candidate", id); else next.delete("candidate");
      return next;
    }, { replace: true });
  }, [setParams]);
  const step = useCallback((direction: 1 | -1) => {
    if (!rows.length) return;
    const at = rows.findIndex((c) => c.candidate_id === selected?.candidate_id);
    const next = rows[Math.min(rows.length - 1, Math.max(0, at + direction))];
    select(next.candidate_id);
    document.getElementById(`row-${next.candidate_id}`)?.scrollIntoView({ block: "nearest" });
  }, [rows, selected?.candidate_id, select]);
  const close = useCallback(() => select(null), [select]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey || (e.target as HTMLElement).closest("input, select, textarea, dialog")) return;
      const direction = e.key === "j" || e.key === "ArrowDown" ? 1 : e.key === "k" || e.key === "ArrowUp" ? -1 : 0;
      if (direction) { e.preventDefault(); step(direction); }
      if (e.key === "/") { e.preventDefault(); document.getElementById("candidate-search")?.focus(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [step]);

  const session = sessions.data?.find((s) => s.id === analysis?.session_id);
  const capturing = !!recordingId && recordingId === analysis?.session_id;
  const rerun = async () => {
    setRunError(null); setProgress(0);
    try {
      const id = await waitForJob(await api.run(analysis!.session_id), setProgress);
      setParams({ analysis: id });
      await sessions.reload();
      toast("Analysis complete.");
    } catch (e) { setRunError((e as Error).message); }
    setProgress(null);
  };
  const filtered = !!query || tier !== "all" || applied > 0;
  const reset = () => { setQuery(""); setTier("all"); setMinScore(0); setApplied(0); };

  return (
    <Page wide title="Clip Candidates" description="Moments where chat rose well above its recent norm. Scores estimate engagement, not entertainment value."
      actions={analysis && (
        <>
          <a className={buttonClass("secondary")} href={api.exportUrl("csv", analysis.id, sort, applied)} download title="Applies the sort and minimum score"><Download aria-hidden className="size-3.5" />CSV</a>
          <a className={buttonClass("secondary")} href={api.exportUrl("json", analysis.id, sort, applied)} download title="Applies the sort and minimum score"><Download aria-hidden className="size-3.5" />JSON</a>
        </>
      )}>
      {(result.error || runError || sessions.error) && <Banner action={<Button size="sm" onClick={() => void result.reload()}>Retry</Button>}>{result.error || runError || sessions.error}</Banner>}

      <div className="flex flex-wrap items-center gap-2">
        <Select aria-label="Session" className="min-w-0 flex-1 basis-64 sm:max-w-md" value={analysis?.session_id ?? ""}
          onChange={(e) => { const s = sessions.data?.find((x) => x.id === e.target.value); if (s?.latest_analysis_id) setParams({ analysis: s.latest_analysis_id }); }}>
          {!analysis && <option value="">No analyses yet</option>}
          {sessions.data?.filter((s) => s.latest_analysis_id).map((s) => (
            <option key={s.id} value={s.id}>{s.channel ?? "unknown"} · {s.kind === "live" ? "live" : "import"} · {s.source_name} · {s.candidate_count} moments</option>
          ))}
        </Select>
        <Button icon={RefreshCw} busy={progress !== null} disabled={!analysis || capturing || session?.message_count === 0} onClick={() => void rerun()}
          title={capturing ? "Stop the capture before re-running" : "Analyze this session again with your current settings"}>Re-run</Button>
        {analysis && (
          <p className="num ml-auto text-[11px] text-mute">{number(analysis.summary.message_count)} msgs · {duration(analysis.summary.span_seconds)} · {duration(analysis.summary.scored_seconds)} scored · {analysis.source}</p>
        )}
      </div>
      {progress !== null && <Progress label="Analyzing" value={progress} />}

      {result.loading && !result.data ? <Panel flush><Skeleton rows={6} /></Panel> : !analysis ? (
        <Panel><Empty icon={ListVideo} title="Nothing analyzed yet" action={<Link className={buttonClass("primary")} to="/analyzer">Analyze a chat log</Link>}>Import a saved log, or capture a live channel, to get ranked moments.</Empty></Panel>
      ) : (
        <>
          <Panel>
            <Timeline points={analysis.timeline} timing={analysis.timing} height={150} markers={markers} selected={selected?.candidate_id} onSelect={select} showScore threshold={analysis.summary.threshold} />
            {analysis.summary.warnings.length > 0 && (
              <details className="mt-2 text-xs text-mute"><summary className="hover:text-soft">Analysis notes ({analysis.summary.warnings.length})</summary>
                <ul className="mt-1 list-disc space-y-0.5 pl-4">{analysis.summary.warnings.map((w) => <li key={w}>{w}</li>)}</ul></details>
            )}
          </Panel>

          <div className="grid items-start gap-3 xl:grid-cols-[minmax(0,1fr)_28rem]">
            <Panel flush>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-line p-2.5">
                <span className="relative min-w-0 flex-1 basis-44">
                  <Search aria-hidden className="absolute top-2 left-2.5 size-3.5 text-mute" />
                  <Input id="candidate-search" type="search" aria-label="Search candidates" placeholder="Search reasons, chat, users  ( / )" value={query} onChange={(e) => setQuery(e.target.value)} className="w-full pl-8" />
                </span>
                <div role="group" aria-label="Strength" className="flex rounded-md border border-line p-0.5">
                  {(["all", "strong", "moderate", "weak"] as const).map((t) => (
                    <button key={t} type="button" aria-pressed={tier === t} onClick={() => setTier(t)} title={t === "all" ? "All strengths" : `Score ${TIERS[t].range}`}
                      className={cx("h-6 rounded px-2 text-xs capitalize transition-colors duration-150", tier === t ? "bg-raised text-ink" : "text-mute hover:text-ink")}>{t}</button>
                  ))}
                </div>
                <label className="flex items-center gap-2 text-xs text-mute">Min score
                  <input type="range" min={0} max={100} step={5} value={minScore} onChange={(e) => setMinScore(Number(e.target.value))} className="w-24" />
                  <span className="num w-6 text-ink">{minScore}</span>
                </label>
                <Select aria-label="Sort by" value={sort} onChange={(e) => setSort(e.target.value as Sort)}>
                  <option value="score">Highest score</option><option value="earliest">Earliest</option><option value="latest">Latest</option>
                </Select>
              </div>
              <div aria-hidden className={cx(COLUMNS, "border-b border-line px-3 py-1.5 text-[11px] text-mute max-sm:hidden")}>
                <span>#</span><span>Score</span><span>Peak · window</span><span className="text-right">Msgs</span><span className="text-right">Chatters</span><span>Main reason</span>
              </div>
              {rows.length ? (
                <ol aria-label="Candidates" className="divide-y divide-line">
                  {rows.map((c) => {
                    const active = c.candidate_id === selected?.candidate_id;
                    return (
                      <li key={c.candidate_id}>
                        <button type="button" id={`row-${c.candidate_id}`} aria-current={active ? "true" : undefined} onClick={() => select(c.candidate_id)}
                          className={cx(COLUMNS, "w-full scroll-mt-32 border-l-2 py-2 pr-3 pl-2.5 text-left transition-colors duration-150", active ? "border-accent bg-raised" : "border-transparent hover:bg-raised/60")}>
                          <span className="num text-[11px] text-mute">{rank.get(c.candidate_id)}</span>
                          <Score value={c.score} />
                          <span className="min-w-0 max-sm:hidden">
                            <span className="num block text-xs">{clock(c.peak, c.timing)}</span>
                            <span className="num block truncate text-[11px] text-mute">{clock(c.start, c.timing)}–{clock(c.end, c.timing)}</span>
                          </span>
                          <span className="num text-right text-xs text-soft max-sm:hidden">{c.message_count}</span>
                          <span className="num text-right text-xs text-soft max-sm:hidden">{c.unique_chatters}</span>
                          <span className="min-w-0">
                            <span className="num block text-[11px] text-mute sm:hidden">{clock(c.peak, c.timing)} · {c.message_count} msgs · {c.unique_chatters} chatters</span>
                            <span className="line-clamp-2 text-xs text-soft">{c.reasons[0]}</span>
                            {(!c.final || c.clip) && <span className="mt-1 flex gap-1.5">{!c.final && <Badge tone="warn">Developing</Badge>}<ClipBadge candidate={c} /></span>}
                          </span>
                        </button>
                      </li>
                    );
                  })}
                </ol>
              ) : (
                <Empty icon={ListVideo} title={filtered ? "No candidates match these filters" : "No candidates detected"}
                  action={filtered ? <Button size="sm" onClick={reset}>Clear filters</Button> : <Link className={buttonClass("secondary", "sm")} to="/settings">Adjust sensitivity</Link>}>
                  {filtered ? "Try a lower minimum score or a different search." : "Chat never rose far enough above its baseline. Raise sensitivity, then re-run."}
                </Empty>
              )}
              {rows.length > 0 && <p className="num border-t border-line px-3 py-1.5 text-[11px] text-mute">{rows.length} shown{filtered && ` of ${all.length}`} · ↑↓ or j/k to move</p>}
            </Panel>

            {wide && (
              <aside aria-label="Candidate details" className="sticky top-16 max-h-[calc(100vh-5rem)] overflow-y-auto rounded-lg border border-line bg-panel">
                {selected ? <CandidateDetail candidate={selected} rank={rank.get(selected.candidate_id)} analysis={analysis} query={query} onStep={step} />
                  : <Empty title="No candidate selected">Choose a row to see why it was flagged.</Empty>}
              </aside>
            )}
          </div>
          {!wide && selected && (
            <Drawer onClose={close}><CandidateDetail candidate={selected} rank={rank.get(selected.candidate_id)} analysis={analysis} query={query} onClose={close} onStep={step} /></Drawer>
          )}
        </>
      )}
    </Page>
  );
}
