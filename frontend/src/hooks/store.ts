import { useSyncExternalStore } from "react";

/** A tiny external store: components re-render only when the value they select changes. */
export function createStore<S>(initial: S) {
  let state = initial;
  const listeners = new Set<() => void>();
  const subscribe = (listener: () => void) => { listeners.add(listener); return () => { listeners.delete(listener); }; };
  return {
    get: () => state,
    set(patch: Partial<S> | ((s: S) => Partial<S>)) {
      state = { ...state, ...(typeof patch === "function" ? patch(state) : patch) };
      listeners.forEach((l) => l());
    },
    /** The selector must return a primitive or a reference held in the state. */
    use: <T>(selector: (s: S) => T): T => useSyncExternalStore(subscribe, () => selector(state)),
  };
}
