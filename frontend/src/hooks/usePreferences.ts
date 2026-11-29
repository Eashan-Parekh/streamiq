import { createStore } from "./store";

export type Sort = "score" | "earliest" | "latest";
export interface Preferences { sort: Sort; minScore: number }

const KEY = "streamiq.preferences";
const DEFAULTS: Preferences = { sort: "score", minScore: 0 };

function load(): Preferences {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? "{}");
    return {
      sort: ["score", "earliest", "latest"].includes(saved.sort) ? saved.sort : DEFAULTS.sort,
      minScore: Number.isFinite(saved.minScore) ? Math.min(100, Math.max(0, saved.minScore)) : DEFAULTS.minScore,
    };
  } catch { return DEFAULTS; }
}

const store = createStore<Preferences>(load());
export const usePreferences = () => ({ sort: store.use((s) => s.sort), minScore: store.use((s) => s.minScore) });
export function savePreferences(patch: Partial<Preferences>) {
  store.set(patch);
  localStorage.setItem(KEY, JSON.stringify(store.get()));
}
