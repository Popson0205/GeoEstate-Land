import { useCallback, useEffect, useRef, useState } from "react";

/** Load something once (and again on reload()); errors are kept to show.
 *  With `every` (milliseconds) it also refreshes itself quietly while the tab is open and visible, and when the tab is
 *  shown again, so what other people do (a surveyor sending a plan) appears without a manual refresh. A failed
 *  refresh keeps what is on screen. */
export function useLoad<T>(f: () => Promise<T>, deps: unknown[] = [], every?: number) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const go = useCallback(f, deps);
  const last = useRef("");
  const put = useCallback((v: T) => { last.current = ""; setData(v); }, []);
  const reload = useCallback(async () => {
    try { const v = await go(); last.current = ""; setData(v); setError(null); } catch (e) { setError(e); }
  }, [go]);
  useEffect(() => { void reload(); }, [reload]);
  useEffect(() => {
    if (!every) return;
    let busy = false;
    const quiet = async () => {
      if (busy || document.visibilityState === "hidden") return;
      busy = true;
      try {
        const v = await go();
        const key = JSON.stringify(v);
        if (key !== last.current) { last.current = key; setData(v); setError(null); }   // only re-render when something changed
      } catch { /* keep what is shown */ } finally { busy = false; }
    };
    const t = window.setInterval(() => void quiet(), every);
    document.addEventListener("visibilitychange", quiet);
    return () => { window.clearInterval(t); document.removeEventListener("visibilitychange", quiet); };
  }, [go, every]);
  return { data, error, reload, setData: put };
}

/** How often the office screens and the surveyor portal look for news. */
export const LIVE_MS = 5000;
