import { Check, FileText, FileUp, Loader2, RefreshCw, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { DetectionRow } from "../components/candidates";
import { Page } from "../components/layout";
import { Banner, Button, buttonClass, cx, Empty, Panel, Progress, Skeleton, Stats } from "../components/ui";
import { useLoad } from "../hooks/useLoad";
import { toast } from "../hooks/useToast";
import { api, uploadChat, waitForJob } from "../services/api";
import { bytes, duration, number } from "../services/format";
import type { Analysis, Candidate, ImportResponse } from "../types";

interface Run { name: string; size: number; local: boolean; upload: number; analysis: number; phase: "upload" | "parse" | "analyze" | "done" | "failed" }

function Steps({ run }: { run: Run }) {
  const order = ["upload", "parse", "analyze", "done"];
  const reached = order.indexOf(run.phase);
  const steps = [run.local ? "Read file" : "Upload", "Parse messages", "Detect moments"];
  return (
    <ol className="flex flex-wrap gap-x-5 gap-y-1 text-xs">
      {steps.map((label, i) => {
        const done = reached > i, active = reached === i;
        return (
          <li key={label} aria-current={active ? "step" : undefined} className={cx("flex items-center gap-1.5", done ? "text-ink" : active ? "text-ink" : "text-mute")}>
            {done ? <Check aria-hidden className="size-3.5 text-good" /> : active ? <Loader2 aria-hidden className="size-3.5 animate-spin text-accent" /> : <span className="num flex size-3.5 items-center justify-center text-[10px]">{i + 1}</span>}
            {label}
          </li>
        );
      })}
    </ol>
  );
}

export function Analyzer() {
  const [dragging, setDragging] = useState(false);
  const [run, setRun] = useState<Run | null>(null);
  const [imported, setImported] = useState<ImportResponse | null>(null);
  const [done, setDone] = useState<{ analysis: Analysis; candidates: Candidate[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();
  const files = useLoad(api.files, []);
  const busy = !!run && run.phase !== "done" && run.phase !== "failed";

  const process = async (file: { name: string; size: number; local: boolean }, load: (progress: (f: number) => void) => Promise<ImportResponse>) => {
    setError(null); setImported(null); setDone(null);
    setRun({ ...file, upload: 0, analysis: 0, phase: file.local ? "parse" : "upload" });
    const update = (patch: Partial<Run>) => setRun((r) => r && { ...r, ...patch });
    try {
      // The server parses as soon as the bytes arrive and reports no percentage for that step.
      const response = await load((f) => update({ upload: f, phase: f >= 1 ? "parse" : "upload" }));
      setImported(response);
      if (response.session) {
        update({ phase: "analyze", upload: 1 });
        const id = await waitForJob(await api.run(response.session.id), (f) => update({ analysis: f }));
        const result = await api.candidates(id);
        setDone({ analysis: result.analysis!, candidates: result.candidates });
        update({ phase: "done", analysis: 1 });
        toast(`Analysis complete: ${result.candidates.length} candidate(s).`);
      } else update({ phase: "failed" });
    } catch (e) { setError((e as Error).message); update({ phase: "failed" }); }
  };
  const upload = (file?: File) => { if (file && !busy) void process({ name: file.name, size: file.size, local: false }, (p) => uploadChat(file, p)); };

  const report = imported?.report;
  return (
    <Page title="Chat Analyzer" description="Analyze saved chat logs. No Twitch account needed; files stay on this Mac." actions={<Link className={buttonClass("ghost")} to="/history">Past sessions</Link>}>
      <div
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setDragging(false); }}
        onDrop={(e) => { e.preventDefault(); setDragging(false); upload(e.dataTransfer.files[0]); }}
        className={cx("flex flex-col items-center gap-2 rounded-lg border border-dashed px-6 py-9 text-center transition-colors duration-150", dragging ? "border-accent bg-accent/5" : "border-line-strong bg-panel")}>
        <Upload aria-hidden strokeWidth={1.5} className={cx("size-6 transition-colors", dragging ? "text-accent" : "text-mute")} />
        <p className="text-sm font-medium">{dragging ? "Release to analyze" : "Drop a chat log here"}</p>
        <p className="text-xs text-mute">JSON, JSONL or TXT with a timestamp on every message</p>
        <Button variant="primary" disabled={busy} onClick={() => input.current?.click()} className="mt-1">Choose file</Button>
        <input ref={input} type="file" accept=".jsonl,.ndjson,.json,.txt,.log" className="hidden" aria-label="Chat log file" onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ""; }} />
      </div>

      {run && (
        <Panel title={<span className="flex items-center gap-2"><FileText aria-hidden className="size-3.5" /><span className="num max-w-[50vw] truncate">{run.name}</span></span>} aside={<span className="num">{bytes(run.size)}</span>}>
          <div className="space-y-3">
            <Steps run={run} />
            {run.phase === "upload" && <Progress label="Uploading" value={run.upload} />}
            {run.phase === "parse" && <Progress label="Reading and validating messages" value={null} />}
            {run.phase === "analyze" && <Progress label="Detecting moments" value={run.analysis} />}
          </div>
        </Panel>
      )}
      {error && <Banner>{error}</Banner>}

      {report && (
        <Panel title="Import results" aside={imported?.already_imported ? "Same file as an earlier import; nothing duplicated" : report.timing !== "none" ? `${report.timing} timestamps` : undefined}>
          <div className="space-y-2.5">
            <Stats items={[
              { label: "Records read", value: number(report.total_records) }, { label: "Messages imported", value: number(report.imported) },
              { label: "Skipped", value: number(report.skipped) }, { label: "Duplicates removed", value: number(report.duplicates) },
            ]} />
            {report.imported === 0 && <Banner>No messages could be imported, so there is nothing to analyze.</Banner>}
            {report.warnings.map((w) => <Banner key={w} tone="warn">{w}</Banner>)}
            {report.skipped > 0 && (
              <details className="text-xs">
                <summary className="text-soft hover:text-ink">Skipped records: {Object.entries(report.skip_reasons).map(([r, n]) => `${n} × ${r}`).join(", ")}</summary>
                <ul className="num mt-2 max-h-44 overflow-auto rounded-md border border-line bg-bg p-2 text-[11px] text-soft">
                  {report.issues.map((i, n) => <li key={n} className="truncate">{i.record ? `record ${i.record}: ` : ""}{i.reason}{i.sample ? ` — ${i.sample}` : ""}</li>)}
                </ul>
              </details>
            )}
          </div>
        </Panel>
      )}

      {done && (
        <Panel flush title="Top candidates" aside={<span className="num">{duration(done.analysis.summary.scored_seconds)} of chat scored · {number(done.analysis.summary.unique_chatters)} chatters</span>}>
          {done.candidates.length ? (
            <ul className="divide-y divide-line">{done.candidates.slice(0, 5).map((c) => <DetectionRow key={c.candidate_id} candidate={c} onOpen={() => navigate(`/candidates?analysis=${done.analysis.id}&candidate=${c.candidate_id}`)} />)}</ul>
          ) : <Empty title="No candidates detected">{done.analysis.summary.warnings.join(" ")}</Empty>}
          <div className="flex flex-wrap gap-2 border-t border-line p-2.5">
            <Button variant="primary" onClick={() => navigate(`/candidates?analysis=${done.analysis.id}`)}>{done.candidates.length ? `Review all ${done.candidates.length}` : "Open timeline"}</Button>
            <a className={buttonClass()} href={api.exportUrl("json", done.analysis.id, "score", 0)} download>Export JSON</a>
            <a className={buttonClass()} href={api.exportUrl("csv", done.analysis.id, "score", 0)} download>Export CSV</a>
          </div>
        </Panel>
      )}

      <Panel flush title="Saved capture files" aside={<Button size="sm" variant="ghost" icon={RefreshCw} onClick={() => void files.reload()}>Refresh</Button>}>
        {files.error ? <div className="p-3"><Banner>{files.error}</Banner></div> : files.data?.files.length ? (
          <ul className="max-h-80 divide-y divide-line overflow-auto">
            {files.data.files.map((f) => (
              <li key={f.name} className="flex items-center gap-3 px-3.5 py-1.5 transition-colors hover:bg-raised/50">
                <FileText aria-hidden className="size-3.5 shrink-0 text-mute" />
                <span className="num min-w-0 flex-1 truncate text-xs">{f.name}</span>
                <span className="num text-[11px] text-mute max-sm:hidden">{new Date(f.modified * 1000).toLocaleDateString()}</span>
                <span className="num w-16 text-right text-[11px] text-mute">{bytes(f.size)}</span>
                <Button size="sm" disabled={busy} onClick={() => void process({ name: f.name, size: f.size, local: true }, () => api.importFile(f.name))}>Analyze</Button>
              </li>
            ))}
          </ul>
        ) : files.loading ? <Skeleton rows={2} /> : <Empty icon={FileUp} title="No saved captures">Live captures are saved to data/captures and listed here.</Empty>}
      </Panel>
    </Page>
  );
}
