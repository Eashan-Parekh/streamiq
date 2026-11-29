import { createStore } from "./store";

export interface Toast { id: number; tone: "good" | "bad" | "info"; text: string }

const store = createStore<{ toasts: Toast[] }>({ toasts: [] });
export const useToasts = () => store.use((s) => s.toasts);
export const dismissToast = (id: number) => store.set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) }));

let next = 1;
export function toast(text: string, tone: Toast["tone"] = "good") {
  const id = next++;
  store.set((s) => ({ toasts: [...s.toasts, { id, tone, text }].slice(-4) }));
  window.setTimeout(() => dismissToast(id), tone === "bad" ? 8000 : 4000);
}
