/**
 * Keeps unsaved work in the browser (IndexedDB), because tablets close pages in the background without asking.
 *
 * Every tab saves under its own id and holds a lock with this id while it is open. Saved work without a lock therefore
 * belongs to a page that was closed, and can be continued.
 */
import type { Snapshot } from '../core/project.ts';

export interface SavedWork {
  id: string;
  time: number;
  view: string; // language shown in the table
  snapshot: Snapshot;
}

const STORE = 'work';
const DELAY = 2000; // ms, also while many texts are translated
const lockName = (id: string) => `translategrid-work-${id}`;

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open('translategrid', 1);
    request.onupgradeneeded = () => request.result.createObjectStore(STORE, { keyPath: 'id' });
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

/** Runs one request and waits until its result is stored. */
async function run<T>(mode: IDBTransactionMode, task: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const database = await open();
  try {
    return await new Promise<T>((resolve, reject) => {
      const transaction = database.transaction(STORE, mode);
      const request = task(transaction.objectStore(STORE));
      transaction.oncomplete = () => resolve(request.result);
      transaction.onabort = transaction.onerror = () => reject(transaction.error);
    });
  } finally {
    database.close();
  }
}

/** Holds the lock until the page is closed. Returns false if another tab has it. */
function hold(id: string): Promise<boolean> {
  return new Promise((resolve, reject) => {
    navigator.locks.request(lockName(id), { ifAvailable: true }, (lock) => {
      resolve(lock !== null);
      return lock ? new Promise(() => {}) : undefined;
    }).catch(reject);
  });
}

export class Autosave {
  private id = '';
  private timer = 0;
  private stored = false;
  private queue: Promise<unknown> = Promise.resolve(); // so that nothing is written after it was deleted
  private readonly current: () => Omit<SavedWork, 'id' | 'time'> | undefined;
  private readonly failed: () => void;

  /**
   * @param current the work to save, or undefined if there is nothing unsaved
   * @param failed called once if the browser doesn't allow saving
   */
  constructor(current: Autosave['current'], failed: () => void) {
    this.current = current;
    this.failed = failed;
    // the last chance on tablets
    document.addEventListener('visibilitychange', () => document.visibilityState === 'hidden' && this.timer && this.save());
    window.addEventListener('pagehide', () => this.timer && this.save());
  }

  /** Must be called after every change. */
  changed(): void {
    this.timer ||= window.setTimeout(() => this.save(), DELAY);
  }

  private save(): void {
    clearTimeout(this.timer);
    this.timer = 0;
    const work = this.current();
    if (!work) return;
    this.stored = true;
    this.enqueue(async () => {
      if (!this.id) {
        const id = crypto.randomUUID();
        await hold(id);
        this.id = id;
      }
      await run('readwrite', (store) => store.put({ ...work, id: this.id, time: Date.now() } satisfies SavedWork));
    });
  }

  private enqueue(task: () => Promise<unknown>): void {
    this.queue = this.queue.then(task).catch((error) => {
      console.warn('Automatic saving failed:', error);
      this.failed();
    });
  }

  /** Must be called when the work was saved as a file or is not wanted any more. */
  clear(): void {
    clearTimeout(this.timer);
    this.timer = 0;
    if (!this.stored) return;
    this.stored = false;
    this.enqueue(() => run('readwrite', (store) => store.delete(this.id)));
  }

  /** Work of pages that were closed, newest first. */
  async closed(): Promise<SavedWork[]> {
    const all = (await run('readonly', (store) => store.getAll())) as SavedWork[];
    const used = new Set((await navigator.locks.query()).held?.map((lock) => lock.name));
    return all.filter((work) => !used.has(lockName(work.id))).sort((a, b) => b.time - a.time);
  }

  /** From now on, this page saves the work. Returns false if another tab was faster. */
  async take(work: SavedWork): Promise<boolean> {
    if (!(await hold(work.id))) return false;
    this.id = work.id;
    this.stored = true;
    return true;
  }

  async discard(work: SavedWork): Promise<void> {
    await run('readwrite', (store) => store.delete(work.id));
  }
}
