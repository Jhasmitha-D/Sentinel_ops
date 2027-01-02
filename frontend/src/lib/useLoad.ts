import { useCallback, useEffect, useRef, useState } from "react";

/** Loads data when deps change. A slow earlier answer never replaces a newer one. */
export function useLoad<T>(load: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const latest = useRef(0);
  const reload = useCallback(async () => {
    const run = ++latest.current;
    try {
      const result = await load();
      if (run === latest.current) { setData(result); setError(null); }
    } catch (e) {
      if (run === latest.current) setError(e);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps, react-hooks/use-memo
  }, deps);
   
  useEffect(() => {
    const runs = latest;
    void reload();
    return () => { runs.current++; };
  }, [reload]);
  return { data, setData, error, reload };
}

export const PAGE_SIZE = 50;

/** A list read one page at a time. One extra row is requested to know if a next page exists. */
export function usePagedList<T>(load: (page: { limit: number; offset: number }) => Promise<T[]>, deps: unknown[]) {
  const key = JSON.stringify(deps);
  const [position, setPosition] = useState({ key, page: 0 });
  const page = position.key === key ? position.page : 0;
  const state = useLoad(() => load({ limit: PAGE_SIZE + 1, offset: page * PAGE_SIZE }), [key, page]);
  return {
    items: state.data?.slice(0, PAGE_SIZE) ?? null, error: state.error, reload: state.reload,
    page, hasNext: (state.data?.length ?? 0) > PAGE_SIZE, setPage: (next: number) => setPosition({ key, page: next }),
  };
}
