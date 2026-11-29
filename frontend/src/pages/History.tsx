import { History as HistoryIcon, Search, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Page } from "../components/layout";
import { Badge, Banner, Button, buttonClass, ConfirmDialog, Empty, Input, Panel, Select, Skeleton } from "../components/ui";
import { useLoad } from "../hooks/useLoad";
import { toast } from "../hooks/useToast";
import { api } from "../services/api";
import { number } from "../services/format";
import type { Session } from "../types";

export function History() {
  const sessions = useLoad(api.sessions, []);
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState("all");
  const [removing, setRemoving] = useState<Session | null>(null);
  const rows = (sessions.data ?? []).filter((s) =>
    (kind === "all" || s.kind === kind) && `${s.channel ?? ""} ${s.source_name ?? ""}`.toLowerCase().includes(query.trim().toLowerCase()));

  const remove = async (session: Session) => {
    try { await api.deleteSession(session.id); toast("Session removed."); }
    catch (e) { toast((e as Error).message, "bad"); }
    await sessions.reload();
  };

  return (
    <Page title="History" description="Every live capture and imported log stored on this Mac."
      actions={<Button onClick={() => void sessions.reload()}>Refresh</Button>}>
      {sessions.error && <Banner>{sessions.error}</Banner>}
      <Panel flush>
        <div className="flex flex-wrap gap-2 border-b border-line p-2.5">
          <span className="relative min-w-0 flex-1">
            <Search aria-hidden className="absolute top-2 left-2.5 size-3.5 text-mute" />
            <Input type="search" aria-label="Search sessions" placeholder="Search channel or file" value={query} onChange={(e) => setQuery(e.target.value)} className="w-full pl-8" />
          </span>
          <Select aria-label="Session type" value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="all">All types</option><option value="live">Live captures</option><option value="import">Imports</option>
          </Select>
        </div>
        {sessions.loading && !sessions.data ? <Skeleton rows={5} /> : rows.length ? (
          <div className="relative overflow-x-auto">
            <table className="w-full min-w-[40rem] text-left">
              <thead className="text-[11px] text-mute"><tr className="border-b border-line">
                <th className="px-3.5 py-1.5 font-normal">Channel</th><th className="px-2 py-1.5 font-normal">Source</th><th className="px-2 py-1.5 font-normal">Added</th>
                <th className="px-2 py-1.5 text-right font-normal">Messages</th><th className="px-2 py-1.5 text-right font-normal">Moments</th><th className="px-3.5 py-1.5"><span className="sr-only">Actions</span></th>
              </tr></thead>
              <tbody className="divide-y divide-line">
                {rows.map((s) => (
                  <tr key={s.id} className="transition-colors hover:bg-raised/50">
                    <td className="px-3.5 py-2">
                      <span className="font-medium">{s.channel ?? "Unknown"}</span>
                      <span className="mt-0.5 flex gap-1.5"><Badge>{s.kind === "live" ? "Live" : "Import"}</Badge>{s.status !== "completed" && <Badge tone={s.status === "capturing" ? "good" : "warn"}>{s.status}</Badge>}</span>
                    </td>
                    <td className="num max-w-56 truncate px-2 py-2 text-xs text-soft" title={s.source_name ?? undefined}>{s.source_name}</td>
                    <td className="num px-2 py-2 text-xs whitespace-nowrap text-soft">{new Date(s.created_at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}</td>
                    <td className="num px-2 py-2 text-right text-xs">{number(s.message_count)}</td>
                    <td className="num px-2 py-2 text-right text-xs">{s.candidate_count}</td>
                    <td className="px-3.5 py-2">
                      <span className="flex justify-end gap-1">
                        {s.latest_analysis_id && <Link className={buttonClass("secondary", "sm")} to={`/candidates?analysis=${s.latest_analysis_id}`}>Open</Link>}
                        <Button size="sm" variant="ghost" icon={Trash2} disabled={s.status === "capturing"} aria-label={`Remove ${s.source_name}`} title={s.status === "capturing" ? "Stop the capture first" : "Remove"} onClick={() => setRemoving(s)} />
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <Empty icon={HistoryIcon} title={sessions.data?.length ? "No sessions match" : "No sessions yet"}>{sessions.data?.length ? "Try another search or type." : "Imports and live captures are listed here."}</Empty>}
      </Panel>
      <ConfirmDialog open={!!removing} title="Remove this session?" confirmLabel="Remove session" onClose={() => setRemoving(null)} onConfirm={() => removing && void remove(removing)}>
        <span className="num break-all">{removing?.source_name}</span> and its analyses are removed from StreamIQ. Capture files on disk are kept.
      </ConfirmDialog>
    </Page>
  );
}
