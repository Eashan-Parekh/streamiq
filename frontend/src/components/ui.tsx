import { AlertTriangle, CheckCircle2, ChevronDown, Info, Loader2, XCircle, type LucideIcon } from "lucide-react";
import { useEffect, useRef, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes } from "react";

export const cx = (...parts: (string | false | null | undefined)[]) => parts.filter(Boolean).join(" ");

// ---------------------------------------------------------------- buttons & inputs

const variants = {
  primary: "bg-accent-strong text-ink border-transparent hover:bg-accent",
  secondary: "bg-raised text-ink border-line hover:border-line-strong",
  ghost: "border-transparent text-soft hover:bg-raised hover:text-ink",
  danger: "border-line text-bad hover:border-bad/50 hover:bg-bad/10",
};
const sizes = { sm: "h-7 px-2 text-xs gap-1.5", md: "h-8 px-3 text-[13px] gap-2" };
type Variant = keyof typeof variants;
type Size = keyof typeof sizes;

export const buttonClass = (variant: Variant = "secondary", size: Size = "md") =>
  cx("inline-flex shrink-0 items-center justify-center rounded-md border font-medium whitespace-nowrap transition-colors duration-150 disabled:pointer-events-none disabled:opacity-40", variants[variant], sizes[size]);

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: Size; icon?: LucideIcon; busy?: boolean };
export function Button({ variant, size, icon: Icon, busy, className, children, disabled, ...props }: ButtonProps) {
  return (
    <button type="button" {...props} disabled={disabled || busy} className={cx(buttonClass(variant, size), !children && (size === "sm" ? "w-7 px-0" : "w-8 px-0"), className)}>
      {busy ? <Loader2 aria-hidden className="size-3.5 animate-spin" /> : Icon && <Icon aria-hidden className="size-3.5" />}
      {children}
    </button>
  );
}

const field = "h-8 rounded-md border border-line bg-bg px-2.5 text-[13px] text-ink placeholder:text-mute transition-colors duration-150 hover:border-line-strong focus:border-accent disabled:opacity-50";

export function Input({ className, ...props }: InputHTMLAttributes<HTMLInputElement>) {
  return <input autoComplete="off" spellCheck={false} {...props} className={cx(field, className)} />;
}

export function Select({ className, children, ...props }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <span className={cx("relative inline-flex min-w-0", className)}>
      <select {...props} className={cx(field, "w-full appearance-none truncate pr-7")}>{children}</select>
      <ChevronDown aria-hidden className="pointer-events-none absolute top-2 right-2 size-3.5 text-mute" />
    </span>
  );
}

export function Switch({ checked, onChange, label, help, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; help?: string; disabled?: boolean }) {
  return (
    <label className="flex cursor-pointer items-start gap-3">
      <input type="checkbox" role="switch" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} className="peer sr-only" />
      <span aria-hidden className={cx("mt-0.5 flex h-4 w-7 shrink-0 items-center rounded-full p-0.5 transition-colors duration-200 peer-focus-visible:outline-2 peer-focus-visible:outline-accent", checked ? "bg-accent-strong" : "bg-line-strong")}>
        <span className={cx("size-3 rounded-full bg-ink transition-transform duration-200", checked && "translate-x-3")} />
      </span>
      <span><span className="block font-medium">{label}</span>{help && <span className="block text-xs text-mute">{help}</span>}</span>
    </label>
  );
}

// ---------------------------------------------------------------- display

const tones = {
  neutral: "border-line text-soft", accent: "border-accent/40 text-accent", good: "border-good/35 text-good",
  warn: "border-warn/35 text-warn", bad: "border-bad/35 text-bad",
};
export function Badge({ tone = "neutral", children }: { tone?: keyof typeof tones; children: ReactNode }) {
  return <span className={cx("inline-flex h-5 items-center gap-1 rounded border px-1.5 text-[11px] font-medium whitespace-nowrap", tones[tone])}>{children}</span>;
}

const dots: Record<string, string> = {
  connected: "bg-good", capturing: "bg-good", connecting: "bg-warn", starting: "bg-warn", reconnecting: "bg-warn",
  waiting: "bg-warn", error: "bg-bad", disconnected: "bg-faint", offline: "bg-faint", unknown: "bg-faint",
};
export function StatusDot({ state, label }: { state: string; label?: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap">
      <span aria-hidden className={cx("size-1.5 rounded-full transition-colors duration-200", dots[state] ?? "bg-faint")} />
      <span className="first-letter:uppercase">{label ?? state}</span>
    </span>
  );
}

export function Panel({ title, aside, children, className, flush }: { title?: ReactNode; aside?: ReactNode; children: ReactNode; className?: string; flush?: boolean }) {
  return (
    <section className={cx("min-w-0 rounded-lg border border-line bg-panel", className)}>
      {(title || aside) && (
        <header className="flex min-h-10 flex-wrap items-center justify-between gap-x-3 border-b border-line px-3.5 py-1.5">
          <h2 className="text-xs font-semibold tracking-wide text-soft">{title}</h2>
          <div className="flex items-center gap-2 text-xs text-mute">{aside}</div>
        </header>
      )}
      <div className={flush ? undefined : "p-3.5"}>{children}</div>
    </section>
  );
}

/** A compact row of figures sharing one surface. */
export function Stats({ items }: { items: { label: string; value: ReactNode; hint?: ReactNode }[] }) {
  return (
    <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line lg:grid-cols-4">
      {items.map((item) => (
        <div key={item.label} className="min-w-0 bg-panel px-3.5 py-2.5">
          <dt className="text-xs text-mute">{item.label}</dt>
          <dd className="num mt-0.5 truncate text-xl font-medium">{item.value}</dd>
          <dd className="h-4 truncate text-[11px] text-mute">{item.hint}</dd>
        </div>
      ))}
    </dl>
  );
}

const banner = {
  bad: { box: "border-bad/30 bg-bad/5", icon: XCircle, color: "text-bad" },
  warn: { box: "border-warn/30 bg-warn/5", icon: AlertTriangle, color: "text-warn" },
  info: { box: "border-line bg-panel", icon: Info, color: "text-mute" },
  good: { box: "border-good/30 bg-good/5", icon: CheckCircle2, color: "text-good" },
};
export function Banner({ tone = "bad", children, action }: { tone?: keyof typeof banner; children: ReactNode; action?: ReactNode }) {
  const { box, icon: Icon, color } = banner[tone];
  return (
    <div role={tone === "bad" ? "alert" : "status"} className={cx("flex animate-enter items-start gap-2.5 rounded-lg border px-3.5 py-2.5", box)}>
      <Icon aria-hidden className={cx("mt-0.5 size-3.5 shrink-0", color)} />
      <div className="min-w-0 flex-1">{children}</div>
      {action}
    </div>
  );
}

export function Empty({ icon: Icon, title, children, action }: { icon?: LucideIcon; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex min-h-32 flex-col items-center justify-center gap-1.5 px-6 py-8 text-center">
      {Icon && <Icon aria-hidden strokeWidth={1.5} className="mb-1 size-5 text-faint" />}
      <p className="font-medium text-soft">{title}</p>
      {children && <p className="max-w-sm text-xs text-mute">{children}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

export function Skeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div role="status" aria-label="Loading" className="space-y-2 p-3.5">
      {Array.from({ length: rows }, (_, i) => <div key={i} className="h-7 animate-pulse rounded bg-raised" />)}
    </div>
  );
}

export function Progress({ label, value, detail }: { label: string; value: number | null; detail?: string }) {
  const percent = value === null ? null : Math.round(value * 100);
  return (
    <div>
      <div className="mb-1 flex justify-between text-xs text-soft"><span>{label}</span><span className="num">{detail ?? (percent === null ? "" : `${percent}%`)}</span></div>
      <div className="h-1 overflow-hidden rounded-full bg-raised" role="progressbar" aria-label={label} aria-valuenow={percent ?? undefined} aria-valuemin={0} aria-valuemax={100}>
        {/* No percentage means the server does not report one: show activity, not a made-up figure. */}
        <div className={cx("h-full rounded-full bg-accent transition-[width] duration-200", percent === null && "w-full animate-pulse opacity-50")} style={percent === null ? undefined : { width: `${percent}%` }} />
      </div>
    </div>
  );
}

/** Hover or focus hint. */
export function Tooltip({ text, children }: { text: string; children: ReactNode }) {
  return (
    <span className="group/tip relative inline-flex">
      {children}
      <span role="tooltip" className="pointer-events-none absolute bottom-full left-1/2 z-30 mb-1.5 w-max max-w-60 -translate-x-1/2 rounded-md border border-line-strong bg-raised px-2 py-1 text-[11px] font-normal text-ink opacity-0 transition-opacity duration-150 group-focus-within/tip:opacity-100 group-hover/tip:opacity-100">{text}</span>
    </span>
  );
}

export function Dialog({ open, onClose, label, children, className }: { open: boolean; onClose: () => void; label: string; children: ReactNode; className?: string }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    if (open && !dialog?.open) dialog?.showModal();
    if (!open && dialog?.open) dialog.close();
  }, [open]);
  return (
    <dialog ref={ref} aria-label={label} onClose={onClose} onClick={(e) => e.target === ref.current && onClose()}
      className={cx("m-auto w-[min(26rem,calc(100vw-2rem))] animate-enter rounded-lg border border-line-strong bg-panel p-0 shadow-2xl", className)}>
      {open && children}
    </dialog>
  );
}

export function ConfirmDialog({ open, title, children, confirmLabel, onConfirm, onClose }: {
  open: boolean; title: string; children: ReactNode; confirmLabel: string; onConfirm: () => void; onClose: () => void;
}) {
  return (
    <Dialog open={open} onClose={onClose} label={title}>
      <div className="p-4">
        <h2 className="text-sm font-semibold">{title}</h2>
        <div className="mt-1.5 text-soft">{children}</div>
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant="danger" onClick={() => { onConfirm(); onClose(); }}>{confirmLabel}</Button>
        </div>
      </div>
    </Dialog>
  );
}
