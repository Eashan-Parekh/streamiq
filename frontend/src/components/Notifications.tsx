import { CheckCircle2, Info, X, XCircle } from "lucide-react";
import { Link } from "react-router-dom";
import { dismissNotice, useLive } from "../hooks/useLive";
import { dismissToast, useToasts } from "../hooks/useToast";
import { clock } from "../services/format";
import { ClipButton } from "./ClipButton";

const ICONS = { good: [CheckCircle2, "text-good"], bad: [XCircle, "text-bad"], info: [Info, "text-mute"] } as const;

export function Notifications() {
  const notices = useLive((s) => s.notices);
  const toasts = useToasts();
  return (
    <div aria-live="polite" className="pointer-events-none fixed right-3 bottom-3 z-50 flex w-[min(21rem,calc(100vw-1.5rem))] flex-col gap-2 *:pointer-events-auto">
      {toasts.map((t) => {
        const [Icon, color] = ICONS[t.tone];
        return (
          <div key={t.id} className="flex animate-slide items-start gap-2.5 rounded-lg border border-line-strong bg-raised px-3 py-2.5 shadow-xl">
            <Icon aria-hidden className={`mt-0.5 size-3.5 shrink-0 ${color}`} />
            <p className="flex-1">{t.text}</p>
            <button type="button" aria-label="Dismiss" className="text-mute hover:text-ink" onClick={() => dismissToast(t.id)}><X className="size-3.5" /></button>
          </div>
        );
      })}
      {notices.map((c) => (
        <div key={c.candidate_id} className="animate-slide rounded-lg border border-line-strong border-l-2 border-l-accent bg-raised p-3 shadow-xl">
          <div className="flex items-center justify-between gap-2">
            <p className="font-medium">Moment detected <span className="num ml-1 text-accent">{Math.round(c.score)}</span></p>
            <button type="button" aria-label="Dismiss" className="text-mute hover:text-ink" onClick={() => dismissNotice(c.candidate_id)}><X className="size-3.5" /></button>
          </div>
          <p className="mt-0.5 line-clamp-2 text-xs text-soft"><span className="num">#{c.channel} {clock(c.peak)}</span> · {c.reasons[0]}</p>
          <div className="mt-2 flex flex-wrap items-center gap-3">
            <ClipButton candidate={c} />
            <Link className="text-xs text-accent hover:underline" onClick={() => dismissNotice(c.candidate_id)}
              to={`/candidates?${new URLSearchParams({ ...(c.analysis_id ? { analysis: c.analysis_id } : {}), candidate: c.candidate_id })}`}>Details</Link>
          </div>
        </div>
      ))}
    </div>
  );
}
