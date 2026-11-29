import { useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Banner, Button, buttonClass, Card, Empty, Page, Progress, Stat } from "../components/ui";
import { useLoad } from "../hooks/useLoad";
import { api, uploadChat, waitForJob } from "../services/api";
import { clock, duration, number } from "../services/format";
import type { Analysis, Candidate, ImportResponse } from "../types";

export function Analyzer() {
  const [dragging, setDragging] = useState(false);
  const [stage, setStage] = useState<{ upload: number; analysis: number; label: string } | null>(null);
  const [imported, setImported] = useState<ImportResponse | null>(null);
  const [done, setDone] = useState<{ analysis: Analysis; candidates: Candidate[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();
  const files = useLoad(api.files, []);
  const sessions = useLoad(api.sessions, []);
  const busy = stage !== null;

  const process = async (label: string, load: (progress: (f: number) => void) => Promise<ImportResponse>) => {
    setError(null); setImported(null); setDone(null);
    setStage({ upload: 0, analysis: 0, label });
    try {
      const response = await load((f) => setStage((s) => s && { ...s, upload: f }));
      setImported(response);
      setStage((s) => s && { ...s, upload: 1 });
      if (response.session) {
        const id = await waitForJob(await api.run(response.session.id), (f) => setStage((s) => s && { ...s, analysis: f }));
        const result = await api.candidates(id);
        setDone({ analysis: result.analysis!, candidates: result.candidates });
      }
    } catch (e) { setError((e as Error).message); }
    setStage(null);
    await sessions.reload();
  };
  const upload = (file?: File) => { if (file && !busy) void process(file.name, (p) => uploadChat(file, p)); };

  const remove = async (id: string, name: string) => {
    if (!confirm(`Remove "${name}" and its analyses from StreamIQ? Capture files on disk are kept.`)) return;
    try { await api.deleteSession(id); setDone(null); setImported(null); } catch (e) { setError((e as Error).message); }
    await sessions.reload();
  };

  const report = imported?.report;
  return (
    <Page title="Chat analyzer" subtitle="Analyze saved chat logs. No Twitch account needed; files never leave this Mac.">
      <div
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => { e.preventDefault(); setDragging(false); upload(e.dataTransfer.files[0]); }}
        className={`flex flex-col items-center gap-3 rounded-xl border border-dashed px-6 py-12 text-center transition ${dragging ? "border-accent bg-accent/10" : "border-line-strong bg-panel"}`}>
        <p className="font-medium">Drop a chat log here</p>
        <p className="text-sm text-mute">.jsonl, .json or .txt with a timestamp on every message</p>
        <Button variant="primary" disabled={busy} onClick={() => input.current?.click()}>Choose file</Button>
        <input ref={input} type="file" accept=".jsonl,.ndjson,.json,.txt,.log" className="hidden" aria-label="Chat log file"
          onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ""; }} />
      </div>

      {error && <Banner>{error}</Banner>}
      {stage && (
        <Card title={stage.label}>
          <div className="space-y-3">
            <Progress label={stage.upload < 1 ? "Uploading" : "Imported"} value={stage.upload} />
            <Progress label={stage.upload >= 1 && !imported ? "Reading messages" : "Analyzing"} value={stage.analysis} />
          </div>
        </Card>
      )}

      {report && (
        <Card title="Import report" aside={imported?.already_imported ? "Same file as an earlier import; messages were not duplicated" : `${report.timing} timestamps`}>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Stat label="Records read" value={number(report.total_records)} />
            <Stat label="Imported" value={number(report.imported)} />
            <Stat label="Skipped" value={number(report.skipped)} />
            <Stat label="Duplicates removed" value={number(report.duplicates)} />
          </div>
          <div className="mt-3 space-y-2">
            {report.imported === 0 && <Banner>No messages could be imported, so there is nothing to analyze.</Banner>}
            {report.warnings.map((w) => <Banner key={w} tone="warn">{w}</Banner>)}
            {report.skipped > 0 && (
              <details className="text-sm">
                <summary className="cursor-pointer text-soft">Skipped records: {Object.entries(report.skip_reasons).map(([r, n]) => `${n} × ${r}`).join(", ")}</summary>
                <ul className="mt-2 max-h-48 overflow-auto rounded-lg border border-line bg-bg p-2 font-mono text-xs text-soft">
                  {report.issues.map((i, n) => <li key={n}>{i.record ? `record ${i.record}: ` : ""}{i.reason}{i.sample ? ` — ${i.sample}` : ""}</li>)}
                </ul>
              </details>
            )}
          </div>
        </Card>
      )}

      {done && (
        <Card title="Results" aside={`${duration(done.analysis.summary.scored_seconds)} of chat scored`}>
          {done.candidates.length ? (
            <ol className="divide-y divide-line">
              {done.candidates.slice(0, 5).map((c, i) => (
                <li key={c.candidate_id} className="flex gap-4 py-2 text-sm">
                  <span className="text-mute">#{i + 1}</span>
                  <span className="w-8 font-semibold tabular-nums">{Math.round(c.score)}</span>
                  <span className="tabular-nums">{clock(c.peak, c.timing)}</span>
                  <span className="min-w-0 flex-1 truncate text-soft">{c.reasons[0]}</span>
                </li>
              ))}
            </ol>
          ) : <Empty title="No candidates detected">{done.analysis.summary.warnings.join(" ")}</Empty>}
          <div className="mt-3 flex gap-2">
            <Button variant="primary" onClick={() => navigate(`/candidates?analysis=${done.analysis.id}`)}>
              {done.candidates.length ? `Review all ${done.candidates.length} candidates` : "Open timeline"}
            </Button>
            <a className={buttonClass()} href={api.exportUrl("json", done.analysis.id, "score", 0)} download>Export JSON</a>
            <a className={buttonClass()} href={api.exportUrl("csv", done.analysis.id, "score", 0)} download>Export CSV</a>
          </div>
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Saved capture files" aside={<button type="button" className="text-accent" onClick={() => void files.reload()}>Refresh</button>}>
          {files.error && <Banner>{files.error}</Banner>}
          {files.data?.files.length ? (
            <ul className="max-h-80 divide-y divide-line overflow-auto">
              {files.data.files.map((f) => (
                <li key={f.name} className="flex items-center gap-3 py-2 text-sm">
                  <span className="min-w-0 flex-1 truncate font-mono text-xs">{f.name}</span>
                  <span className="text-xs text-mute">{(f.size / 1024).toFixed(0)} KB</span>
                  <Button className="h-7 text-xs" disabled={busy} onClick={() => void process(f.name, () => api.importFile(f.name))}>Analyze</Button>
                </li>
              ))}
            </ul>
          ) : <Empty title="No files in data/captures">{files.data?.directory}</Empty>}
        </Card>
        <Card title="Sessions">
          {sessions.data?.length ? (
            <ul className="max-h-80 divide-y divide-line overflow-auto">
              {sessions.data.map((s) => (
                <li key={s.id} className="flex items-center gap-3 py-2 text-sm">
                  <span className="min-w-0 flex-1">
                    <span className="block truncate">{s.channel ?? "unknown channel"} <span className="text-mute">· {s.kind === "live" ? "live" : "import"}{s.status !== "completed" ? ` · ${s.status}` : ""}</span></span>
                    <span className="block truncate text-xs text-mute">{s.source_name} · {number(s.message_count)} messages · {s.candidate_count} candidates</span>
                  </span>
                  {s.latest_analysis_id && <Link className="text-xs text-accent" to={`/candidates?analysis=${s.latest_analysis_id}`}>Open</Link>}
                  <Button variant="ghost" className="h-7 text-xs" disabled={busy || s.status === "capturing"} onClick={() => void remove(s.id, s.source_name ?? s.id)}>Remove</Button>
                </li>
              ))}
            </ul>
          ) : <Empty title="No sessions yet">Imports and live captures are listed here.</Empty>}
        </Card>
      </div>
    </Page>
  );
}
