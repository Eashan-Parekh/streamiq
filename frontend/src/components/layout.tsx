import { Command, FileUp, History, LayoutDashboard, ListVideo, Menu, Radio, Search, Settings, X, Zap, type LucideIcon } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { useLive } from "../hooks/useLive";
import { useLoad } from "../hooks/useLoad";
import { usePoll } from "../hooks/usePoll";
import { api } from "../services/api";
import { cx, Dialog, StatusDot, Tooltip } from "./ui";

export const NAV: { to: string; label: string; icon: LucideIcon; keywords: string }[] = [
  { to: "/", label: "Overview", icon: LayoutDashboard, keywords: "dashboard home" },
  { to: "/live", label: "Live Capture", icon: Radio, keywords: "chat connect record" },
  { to: "/auto", label: "Auto Clips", icon: Zap, keywords: "streamers monitor publish review" },
  { to: "/candidates", label: "Clip Candidates", icon: ListVideo, keywords: "moments scores export" },
  { to: "/analyzer", label: "Chat Analyzer", icon: FileUp, keywords: "upload import file" },
  { to: "/history", label: "History", icon: History, keywords: "sessions past delete" },
  { to: "/settings", label: "Settings", icon: Settings, keywords: "twitch sensitivity weights preferences" },
];

export function Logo() {
  return (
    <svg viewBox="0 0 24 24" className="size-6 shrink-0" aria-hidden>
      <rect width="23" height="23" x="0.5" y="0.5" rx="6" className="fill-raised stroke-line-strong" />
      <path d="M4 13h3l2.5-6 4 11 3-8 1.5 3H20" fill="none" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="stroke-accent" />
    </svg>
  );
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const online = useLive((s) => s.online);
  const state = useLive((s) => s.stats?.state ?? "disconnected");
  const channel = useLive((s) => s.stats?.channel ?? null);
  const capturing = useLive((s) => !!s.stats?.recording);
  // In the drawer labels always show; the docked rail hides them below the lg breakpoint.
  const label = onNavigate ? "" : "max-lg:sr-only";
  return (
    <div className="flex h-full flex-col px-2 py-3">
      <Link to="/" onClick={onNavigate} className="mb-3 flex items-center gap-2.5 rounded-md px-2 py-1">
        <Logo />
        <span className={cx("text-sm font-semibold tracking-tight", label)}>StreamIQ</span>
      </Link>
      <nav aria-label="Main" className="space-y-px">
        {NAV.map(({ to, label: text, icon: Icon }) => (
          <NavLink key={to} to={to} end={to === "/"} onClick={onNavigate} title={text}
            className={({ isActive }) => cx("flex h-8 items-center gap-2.5 rounded-md px-2.5 font-medium transition-colors duration-150",
              isActive ? "bg-raised text-ink [&>svg]:text-accent" : "text-soft hover:bg-raised/60 hover:text-ink")}>
            <Icon aria-hidden className="size-4 shrink-0 transition-colors duration-150" />
            <span className={label}>{text}</span>
          </NavLink>
        ))}
      </nav>
      <div className="mt-auto space-y-1 px-2.5 text-xs">
        <div title={online ? `Chat: ${state}` : "Backend offline"}>
          {online ? <StatusDot state={state} label={<span className={label}>{state === "disconnected" ? "No live chat" : state}</span>} />
            : <StatusDot state="error" label={<span className={label}>Backend offline</span>} />}
        </div>
        <p className={cx("truncate text-mute", label)}>{channel ? `#${channel}${capturing ? " · recording" : ""}` : "No active channel"}</p>
        <p className={cx("num pt-2 text-[11px] text-faint", label)}>v{__APP_VERSION__}</p>
      </div>
    </div>
  );
}

function CommandMenu({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [query, setQuery] = useState("");
  const [index, setIndex] = useState(0);
  const navigate = useNavigate();
  const results = NAV.filter((n) => `${n.label} ${n.keywords}`.toLowerCase().includes(query.trim().toLowerCase()));
  useEffect(() => { if (open) { setQuery(""); setIndex(0); } }, [open]);
  const go = (to: string) => { onClose(); navigate(to); };
  return (
    <Dialog open={open} onClose={onClose} label="Go to page" className="mt-[15vh]">
      <div className="flex items-center gap-2 border-b border-line px-3">
        <Search aria-hidden className="size-4 text-mute" />
        <input autoFocus value={query} placeholder="Go to…" aria-label="Search pages" aria-controls="command-results"
          className="h-11 flex-1 bg-transparent text-sm outline-none placeholder:text-mute"
          onChange={(e) => { setQuery(e.target.value); setIndex(0); }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown" || e.key === "ArrowUp") {
              e.preventDefault();
              setIndex((i) => (i + (e.key === "ArrowDown" ? 1 : -1) + results.length) % Math.max(1, results.length));
            }
            if (e.key === "Enter" && results[index]) go(results[index].to);
          }} />
      </div>
      <ul id="command-results" className="p-1.5">
        {results.map(({ to, label, icon: Icon }, i) => (
          <li key={to}>
            <button type="button" onClick={() => go(to)} onMouseMove={() => setIndex(i)}
              className={cx("flex h-9 w-full items-center gap-2.5 rounded-md px-2.5 text-left", i === index ? "bg-raised text-ink" : "text-soft")}>
              <Icon aria-hidden className="size-4" />{label}
            </button>
          </li>
        ))}
        {!results.length && <li className="px-2.5 py-3 text-mute">No matching page.</li>}
      </ul>
    </Dialog>
  );
}

/** Twitch sign-in and live status, shown in every page header. */
function HeaderStatus() {
  const twitch = useLoad(api.twitch, []);
  usePoll(twitch.reload, 60000);
  const channel = useLive((s) => s.stats?.channel ?? null);
  const state = useLive((s) => s.stats?.state ?? "disconnected");
  const t = twitch.data;
  return (
    <div className="flex items-center gap-3 text-xs text-soft max-md:hidden">
      {channel && <Link to="/live" className="rounded hover:text-ink"><StatusDot state={state} label={<span className="num">#{channel}</span>} /></Link>}
      <Link to="/settings" className="rounded hover:text-ink">
        <StatusDot state={t?.connected ? (t.missing_scopes.length ? "waiting" : "connected") : "disconnected"}
          label={!t ? "Checking Twitch…" : t.connected ? `Twitch: ${t.login}` : "Twitch not connected"} />
      </Link>
    </div>
  );
}

export function Page({ title, description, actions, children, wide }: { title: string; description: string; actions?: ReactNode; children: ReactNode; wide?: boolean }) {
  useEffect(() => { document.title = `${title} · StreamIQ`; }, [title]);
  return (
    <>
      <header className="sticky top-0 z-20 border-b border-line bg-bg/95 max-md:top-11">
        <div className={cx("mx-auto flex min-h-13 flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2 lg:px-6", wide ? "max-w-[100rem]" : "max-w-6xl")}>
          <div className="min-w-0 flex-1 basis-56">
            <h1 className="text-sm font-semibold tracking-tight">{title}</h1>
            <p className="truncate text-xs text-mute" title={description}>{description}</p>
          </div>
          <HeaderStatus />
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </div>
      </header>
      <div className={cx("mx-auto w-full animate-enter space-y-3 p-4 lg:px-6", wide ? "max-w-[100rem]" : "max-w-6xl")}>{children}</div>
    </>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const [drawer, setDrawer] = useState(false);
  const [menu, setMenu] = useState(false);
  const location = useLocation();
  useEffect(() => { setDrawer(false); window.scrollTo(0, 0); }, [location.pathname]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setMenu((m) => !m); }
      if (e.key === "Escape") setDrawer(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  return (
    <div className="min-h-screen md:pl-14 lg:pl-52">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-raised focus:px-3 focus:py-2">Skip to content</a>
      <aside className="fixed inset-y-0 left-0 z-30 w-14 border-r border-line bg-panel max-md:hidden lg:w-52">
        <Sidebar />
        <div className="absolute right-2 bottom-2 max-lg:hidden">
          <Tooltip text="Go to a page (⌘K)">
            <button type="button" onClick={() => setMenu(true)} aria-label="Open page search" className="flex h-6 items-center gap-0.5 rounded border border-line px-1.5 text-[11px] text-mute hover:text-ink">
              <Command aria-hidden className="size-3" />K
            </button>
          </Tooltip>
        </div>
      </aside>
      <div className="sticky top-0 z-30 flex h-11 items-center gap-2.5 border-b border-line bg-panel px-3 md:hidden">
        <button type="button" onClick={() => setDrawer(true)} aria-label="Open navigation" aria-expanded={drawer} className="rounded p-1.5 text-soft"><Menu className="size-4" /></button>
        <Logo /><span className="font-semibold">StreamIQ</span>
      </div>
      {drawer && (
        <div className="fixed inset-0 z-40 md:hidden">
          <button type="button" aria-label="Close navigation" onClick={() => setDrawer(false)} className="absolute inset-0 animate-fade bg-black/60" />
          <div className="relative h-full w-60 animate-fade border-r border-line bg-panel">
            <button type="button" aria-label="Close navigation" onClick={() => setDrawer(false)} className="absolute top-4 right-3 text-mute"><X className="size-4" /></button>
            <Sidebar onNavigate={() => setDrawer(false)} />
          </div>
        </div>
      )}
      <main id="main">{children}</main>
      <CommandMenu open={menu} onClose={() => setMenu(false)} />
    </div>
  );
}
