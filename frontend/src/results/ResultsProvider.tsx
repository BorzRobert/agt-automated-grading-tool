import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ResultsContext, type ResultsContextValue, type StoredResults } from "./ResultsContext";
import { readBatchResults } from "./resultsData";
import {
  clearResultsZip,
  loadResultsZip,
  saveResultsZip,
  subscribeToResultsChanges,
} from "./resultsStorage";

const blobToBytes = async (blob: Blob): Promise<Uint8Array> => new Uint8Array(await new Response(blob).arrayBuffer());

const loadStoredResults = async (): Promise<StoredResults | null> => {
  const zipBytes = await loadResultsZip();
  if (!zipBytes) return null;
  try {
    return { batch: readBatchResults(zipBytes), zipBytes };
  } catch {
    return null;
  }
};

export const ResultsProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [ready, setReady] = useState(false);
  const [results, setResults] = useState<StoredResults | null>(null);
  const [persisted, setPersistedState] = useState(true);
  const persistedRef = useRef(true);
  const setPersisted = useCallback((value: boolean) => {
    persistedRef.current = value;
    setPersistedState(value);
  }, []);

  useEffect(() => {
    let cancelled = false;
    const reload = () => {
      void loadStoredResults().then((stored) => {
        if (cancelled) return;
        // A tab that could not persist its results keeps them in memory even if storage is empty.
        setResults((current) => stored ?? (persistedRef.current ? null : current));
        setReady(true);
      });
    };
    reload();
    const unsubscribe = subscribeToResultsChanges(reload);
    return () => {
      cancelled = true;
      unsubscribe();
    };
  }, []);

  const setResultsFromZip = useCallback(async (zip: Blob) => {
    const zipBytes = await blobToBytes(zip);
    const batch = readBatchResults(zipBytes);
    setResults({ batch, zipBytes });
    setReady(true);
    setPersisted(await saveResultsZip(zipBytes));
  }, [setPersisted]);

  const clearResults = useCallback(async () => {
    setResults(null);
    setPersisted(true);
    await clearResultsZip();
  }, [setPersisted]);

  const value = useMemo<ResultsContextValue>(
    () => ({ ready, results, persisted, setResultsFromZip, clearResults }),
    [ready, results, persisted, setResultsFromZip, clearResults],
  );

  return <ResultsContext.Provider value={value}>{children}</ResultsContext.Provider>;
};
