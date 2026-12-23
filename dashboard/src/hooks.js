import { useCallback, useEffect, useRef, useState } from 'react';

/* Runs one request at a time, so a double click cannot send it twice.
 * `busy` is true while it runs and `error` says why the last one failed. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const running = useRef(false);
  async function run(action) {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setError('');
    try { await action(); } catch (e) { setError(e.message); }
    running.current = false;
    setBusy(false);
  }
  return { busy, error, run };
}

/* Returns a function that asks for `load`. It runs almost at once, then at most every `ms`,
 * however many events ask for it. */
export function useReload(load, ms) {
  const latest = useRef(load);
  const timer = useRef(null);
  const last = useRef(0);
  useEffect(() => { latest.current = load; });
  useEffect(() => () => { clearTimeout(timer.current); timer.current = null; }, []);
  return useCallback(() => {
    timer.current ??= setTimeout(() => {
      timer.current = null;
      last.current = Date.now();
      latest.current();
    }, Math.max(100, last.current + ms - Date.now()));
  }, [ms]);
}

/* Calls `load` every `ms` while the page is on the screen. */
export function usePoll(load, ms) {
  const latest = useRef(load);
  useEffect(() => { latest.current = load; });
  useEffect(() => {
    const timer = setInterval(() => { if (!document.hidden) latest.current(); }, ms);
    return () => clearInterval(timer);
  }, [ms]);
}

/* Whether the browser tab is on the screen. */
export function useVisible() {
  const [visible, setVisible] = useState(!document.hidden);
  useEffect(() => {
    const update = () => setVisible(!document.hidden);
    document.addEventListener('visibilitychange', update);
    return () => document.removeEventListener('visibilitychange', update);
  }, []);
  return visible;
}
