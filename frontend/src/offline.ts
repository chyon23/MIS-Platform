// Field reports when the network drops: what a DSR typed, photographed or recorded waits on the phone (IndexedDB)
// until the network is back, then they open it, check the draft and send, as always. A report they already
// confirmed waits in the outbox and is sent by itself. Nothing here leaves the phone except through the normal API.

export interface Queued { id?: number; at: string; text: string; branchId: string | null; photos: Blob[]; audio: Blob | null }

const DB = "mis-offline", STORE = "inputs", OUTBOX = "mis_outbox";

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB, 1);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE, { keyPath: "id", autoIncrement: true });
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function run<T>(mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await open();
  return new Promise((resolve, reject) => {
    const req = fn(db.transaction(STORE, mode).objectStore(STORE));
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

export const saveInput = (q: Queued) => run("readwrite", (s) => s.add(q));
export const listInputs = () => run<Queued[]>("readonly", (s) => s.getAll());
export const dropInput = (id: number) => run("readwrite", (s) => s.delete(id));

/** A fetch that never reached the server (no network), as opposed to the server answering with an error. */
export const isNetworkError = (e: unknown) => e instanceof TypeError || !navigator.onLine;

export const outbox = (): object[] => JSON.parse(localStorage.getItem(OUTBOX) ?? "[]");
export const setOutbox = (items: object[]) => localStorage.setItem(OUTBOX, JSON.stringify(items));
