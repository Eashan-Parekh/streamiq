import { NavLink, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { ClipButton } from "./components/ClipButton";
import { StatusDot } from "./components/ui";
import { useLive } from "./hooks/useLive";
import { clock } from "./services/format";
import { Analyzer } from "./pages/Analyzer";
import { AutoClips } from "./pages/AutoClips";
import { Candidates } from "./pages/Candidates";
import { Dashboard } from "./pages/Dashboard";
import { LiveCapture } from "./pages/LiveCapture";
import { Settings } from "./pages/Settings";

const LINKS = [["/", "Dashboard"], ["/live", "Live capture"], ["/auto", "Auto clips"], ["/candidates", "Clip candidates"], ["/analyzer", "Chat analyzer"], ["/settings", "Settings"]];

function Notifications() {
  const { notices, dismiss } = useLive();
  const navigate = useNavigate();
  const onLive = useLocation().pathname === "/live";
  return (
    <div aria-live="polite" className="fixed right-4 bottom-4 z-50 w-80 space-y-2">
      {notices.map((c) => (
        <div key={c.candidate_id} className="rounded-xl border border-score/50 bg-raised p-3 shadow-2xl">
          <div className="flex items-start justify-between gap-2">
            <p className="text-sm font-medium">Moment detected · {Math.round(c.score)}</p>
            <button type="button" aria-label="Dismiss" className="text-mute hover:text-ink" onClick={() => dismiss(c.candidate_id)}>✕</button>
          </div>
          <p className="mt-1 text-xs text-soft">#{c.channel} at {clock(c.peak)} — {c.reasons[0]}</p>
          <div className="mt-2"><ClipButton candidate={c} /></div>
          {!onLive && <button type="button" className="mt-2 text-xs text-accent" onClick={() => { dismiss(c.candidate_id); navigate("/live"); }}>View →</button>}
        </div>
      ))}
    </div>
  );
}

export function App() {
  const { stats, online } = useLive();
  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <aside className="border-line bg-panel/60 md:sticky md:top-0 md:flex md:h-screen md:w-56 md:flex-col md:border-r max-md:border-b">
        <div className="flex items-center gap-2.5 px-5 py-5">
          <svg viewBox="0 0 24 24" className="size-7" aria-hidden><rect width="24" height="24" rx="6" fill="#8b7cf6" /><path d="M4 14h3l2-7 4 12 3-9 1.5 4H20" stroke="white" strokeWidth="2" fill="none" /></svg>
          <span className="text-base font-semibold tracking-tight">StreamIQ</span>
        </div>
        <nav className="flex gap-1 overflow-x-auto px-3 max-md:pb-3 md:flex-col">
          {LINKS.map(([to, label]) => (
            <NavLink key={to} to={to} end={to === "/"}
              className={({ isActive }) => `rounded-lg px-3 py-2 text-sm whitespace-nowrap transition ${isActive ? "bg-raised text-ink" : "text-mute hover:text-soft"}`}>
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto space-y-1 border-t border-line px-5 py-4 max-md:hidden">
          {online ? <StatusDot state={stats?.state ?? "disconnected"} /> : <StatusDot state="error" label="Backend offline" />}
          <p className="truncate text-xs text-mute">{stats?.channel ? `#${stats.channel}${stats.capturing ? " · recording" : ""}` : "No active channel"}</p>
        </div>
      </aside>
      <main className="min-w-0 flex-1">
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/live" element={<LiveCapture />} />
          <Route path="/auto" element={<AutoClips />} />
          <Route path="/candidates" element={<Candidates />} />
          <Route path="/analyzer" element={<Analyzer />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="*" element={<Dashboard />} />
        </Routes>
      </main>
      <Notifications />
    </div>
  );
}
