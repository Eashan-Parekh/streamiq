import type { ButtonHTMLAttributes, ReactNode } from "react";

export function Page({ title, subtitle, actions, children }: { title: string; subtitle?: string; actions?: ReactNode; children: ReactNode }) {
  return (
    <div className="mx-auto w-full max-w-6xl px-5 py-7 md:px-8">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
          {subtitle && <p className="mt-1 text-sm text-mute">{subtitle}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </header>
      <div className="space-y-4">{children}</div>
    </div>
  );
}

export function Card({ title, aside, children, className = "" }: { title?: ReactNode; aside?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`min-w-0 rounded-xl border border-line bg-panel p-4 ${className}`}>
      {(title || aside) && (
        <div className="mb-3 flex items-center justify-between gap-3">
          <h2 className="text-[13px] font-medium text-soft">{title}</h2>
          <div className="text-xs text-mute">{aside}</div>
        </div>
      )}
      {children}
    </section>
  );
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: ReactNode }) {
  return (
    <div className="min-w-0 rounded-xl border border-line bg-panel px-4 py-3">
      <div className="text-xs text-mute">{label}</div>
      <div className="mt-1 truncate text-2xl font-semibold tracking-tight">{value}</div>
      <div className="mt-0.5 h-4 truncate text-xs text-mute">{hint}</div>
    </div>
  );
}

const variants = {
  primary: "bg-accent text-white hover:brightness-110 border-transparent",
  secondary: "border-line-strong bg-raised text-ink hover:border-mute",
  danger: "border-bad/40 text-bad hover:bg-bad/10",
  ghost: "border-transparent text-soft hover:text-ink hover:bg-raised",
};
export const buttonClass = (variant: keyof typeof variants = "secondary") =>
  `inline-flex h-9 items-center justify-center gap-2 rounded-lg border px-3.5 text-sm font-medium transition disabled:pointer-events-none disabled:opacity-40 ${variants[variant]}`;

export function Button({ variant = "secondary", className = "", ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: keyof typeof variants }) {
  return <button type="button" {...props} className={`${buttonClass(variant)} ${className}`} />;
}

export const inputClass = "h-9 rounded-lg border border-line-strong bg-bg px-3 text-sm outline-none focus:border-accent disabled:opacity-50";

export function Banner({ tone = "bad", children }: { tone?: "bad" | "warn" | "info" | "good"; children: ReactNode }) {
  const styles = {
    bad: "border-bad/30 bg-bad/10", warn: "border-warn/30 bg-warn/10",
    info: "border-line-strong bg-raised", good: "border-good/30 bg-good/10",
  };
  const icon = { bad: "✕", warn: "!", info: "i", good: "✓" };
  return (
    <div role={tone === "bad" ? "alert" : "status"} className={`flex gap-3 rounded-lg border px-4 py-3 text-sm ${styles[tone]}`}>
      <span aria-hidden className="font-semibold text-soft">{icon[tone]}</span>
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="flex min-h-32 flex-col items-center justify-center gap-2 px-6 py-8 text-center">
      <div className="text-sm font-medium text-soft">{title}</div>
      {children && <div className="max-w-md text-xs leading-relaxed text-mute">{children}</div>}
    </div>
  );
}

export function Progress({ label, value }: { label: string; value: number }) {
  const percent = Math.round(value * 100);
  return (
    <div>
      <div className="mb-1.5 flex justify-between text-xs text-soft"><span>{label}</span><span className="tabular-nums">{percent}%</span></div>
      <div className="h-1.5 overflow-hidden rounded-full bg-raised" role="progressbar" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100} aria-label={label}>
        <div className="h-full rounded-full bg-accent transition-[width] duration-300" style={{ width: `${percent}%` }} />
      </div>
    </div>
  );
}

const dots: Record<string, string> = {
  connected: "bg-good", connecting: "bg-warn animate-pulse", reconnecting: "bg-warn animate-pulse", error: "bg-bad", disconnected: "bg-mute",
};
export function StatusDot({ state, label }: { state: string; label?: string }) {
  return (
    <span className="inline-flex items-center gap-2 text-sm">
      <span aria-hidden className={`size-2 rounded-full ${dots[state] ?? "bg-mute"}`} />
      <span className="capitalize">{label ?? state}</span>
    </span>
  );
}
