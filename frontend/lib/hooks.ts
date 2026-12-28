import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { textOf } from "./format";

// The request key guards against rendering stale evidence after a base switch.
export function useQuery<T>(path: string | null, refreshMs = 0) {
  const [state, set] = useState<{ path: string; data?: T; error?: string }>();
  const [revision, invalidate] = useState(0);
  const reload = useCallback(() => invalidate((n) => n + 1), []);
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function load(key: string) {
      try {
        const data = await api<T>(key, "GET", undefined, controller.signal);
        if (!controller.signal.aborted) set({ path: key, data });
      } catch (e) {
        if (!controller.signal.aborted) set({ path: key, error: textOf(e) });
      } finally {
        if (refreshMs && !controller.signal.aborted) timer = setTimeout(() => load(key), refreshMs);
      }
    }
    void load(path);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [path, refreshMs, revision]);
  const current = state?.path === path ? state : undefined;
  return { data: current?.data, error: current?.error, loading: !!path && !current, reload };
}
export function useAction() {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  async function run(fn: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (err) {
      setError(textOf(err));
    } finally {
      setBusy(false);
      lock.current = false;
    }
  }
  return { busy, error, run, reset: () => setError("") };
}
