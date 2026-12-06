import { createContext, useContext } from "react";
import type { BatchResults } from "./resultsData";

export interface StoredResults {
  batch: BatchResults;
  zipBytes: Uint8Array;
}

export interface ResultsContextValue {
  /** False until the stored results (if any) have been looked up. */
  ready: boolean;
  results: StoredResults | null;
  /** False when IndexedDB is unavailable and results only live in this tab until it is reloaded. */
  persisted: boolean;
  /** Parses and keeps a result ZIP; rejects with a user-friendly message when it cannot be used. */
  setResultsFromZip: (zip: Blob) => Promise<void>;
  clearResults: () => Promise<void>;
}

const noop: ResultsContextValue = {
  ready: true,
  results: null,
  persisted: true,
  setResultsFromZip: async () => {},
  clearResults: async () => {},
};

export const ResultsContext = createContext<ResultsContextValue>(noop);

export const useResults = () => useContext(ResultsContext);
