import { useEffect } from "react";

/** Call `task` on an interval while the tab is visible. */
export function usePoll(task: () => unknown, milliseconds: number, active = true) {
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => { if (!document.hidden) void task(); }, milliseconds);
    return () => clearInterval(timer);
  }, [task, milliseconds, active]);
}
