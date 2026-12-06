// The latest result ZIP is kept in IndexedDB: it is shared by every tab of the origin (so /results works in a
// new tab), copes with large binary data, and survives reloads. Each function resolves to a safe value when
// IndexedDB is unavailable (private mode, old browsers, tests) so callers can fall back to in-memory state.

const DB_NAME = "agt-results";
const STORE_NAME = "batches";
const RECORD_KEY = "latest";
const CHANNEL_NAME = "agt-results";

const openDatabase = (): Promise<IDBDatabase | null> =>
  new Promise((resolve) => {
    if (typeof indexedDB === "undefined") {
      resolve(null);
      return;
    }
    try {
      const request = indexedDB.open(DB_NAME, 1);
      request.onupgradeneeded = () => request.result.createObjectStore(STORE_NAME);
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => resolve(null);
      request.onblocked = () => resolve(null);
    } catch {
      resolve(null);
    }
  });

const runRequest = async <T>(
  mode: IDBTransactionMode,
  action: (store: IDBObjectStore) => IDBRequest<T>,
): Promise<{ ok: boolean; value: T | undefined }> => {
  const db = await openDatabase();
  if (!db) return { ok: false, value: undefined };

  return new Promise((resolve) => {
    try {
      const transaction = db.transaction(STORE_NAME, mode);
      const request = action(transaction.objectStore(STORE_NAME));
      transaction.oncomplete = () => {
        db.close();
        resolve({ ok: true, value: request.result });
      };
      transaction.onerror = transaction.onabort = () => {
        db.close();
        resolve({ ok: false, value: undefined });
      };
    } catch {
      db.close();
      resolve({ ok: false, value: undefined });
    }
  });
};

const notifyOtherTabs = () => {
  if (typeof BroadcastChannel === "undefined") return;
  const channel = new BroadcastChannel(CHANNEL_NAME);
  channel.postMessage("changed");
  channel.close();
};

/** Returns false when the data could not be persisted. */
export const saveResultsZip = async (zipBytes: Uint8Array): Promise<boolean> => {
  const buffer = zipBytes.buffer.slice(zipBytes.byteOffset, zipBytes.byteOffset + zipBytes.byteLength);
  const { ok } = await runRequest("readwrite", (store) => store.put(buffer, RECORD_KEY));
  if (ok) notifyOtherTabs();
  return ok;
};

export const loadResultsZip = async (): Promise<Uint8Array | null> => {
  const { value } = await runRequest("readonly", (store) => store.get(RECORD_KEY));
  return value instanceof ArrayBuffer ? new Uint8Array(value) : null;
};

export const clearResultsZip = async (): Promise<void> => {
  const { ok } = await runRequest("readwrite", (store) => store.delete(RECORD_KEY));
  if (ok) notifyOtherTabs();
};

/** Calls `listener` when another tab saved or cleared results; returns an unsubscribe function. */
export const subscribeToResultsChanges = (listener: () => void): (() => void) => {
  if (typeof BroadcastChannel === "undefined") return () => {};
  const channel = new BroadcastChannel(CHANNEL_NAME);
  channel.onmessage = listener;
  return () => channel.close();
};
