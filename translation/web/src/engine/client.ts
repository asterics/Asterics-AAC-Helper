/** Offline translation for the user interface. The work is done in a worker, so the page stays responsive. */
import { Catalogue, downloadSize } from '../core/models.ts';
import type { RawTranslate } from '../core/rules.ts';
import type { ModelInfo } from '../core/types.ts';
import type { Call, Reply } from './protocol.ts';
import type { InstalledModel } from './store.ts';

interface Pending {
  resolve(value: unknown): void;
  reject(error: Error): void;
  onProgress?: ((bytes: number) => void) | undefined;
}

export class OfflineEngine {
  private readonly server: string;
  private readonly pending = new Map<number, Pending>();
  private worker: Worker | undefined;
  private count = 0;

  /** @param server folder with index.json and the models, see tools/fetch_models.py */
  constructor(server = 'models/') {
    this.server = new URL(server.replace(/\/?$/, '/'), document.baseURI).href;
  }

  private start(): Worker {
    const worker = new Worker(new URL('./worker.ts', import.meta.url), { type: 'module' });
    worker.onmessage = ({ data }: MessageEvent<Reply>) => {
      const call = this.pending.get(data.number);
      if (!call) return;
      if ('progress' in data) {
        call.onProgress?.(data.progress);
        return;
      }
      this.pending.delete(data.number);
      if ('error' in data) call.reject(data.aborted ? new DOMException('Cancelled', 'AbortError') : new Error(data.error));
      else call.resolve(data.result);
    };
    worker.onerror = (event) => {
      event.preventDefault();
      this.stop(`The translation engine stopped: ${event.message || 'unknown error'}`);
    };
    return worker;
  }

  private call(call: Call, onProgress?: (bytes: number) => void, signal?: AbortSignal): Promise<unknown> {
    return new Promise((resolve, reject) => {
      signal?.throwIfAborted();
      const number = ++this.count;
      this.worker ??= this.start();
      this.pending.set(number, { resolve, reject, onProgress });
      signal?.addEventListener('abort', () => this.pending.has(number) && this.worker?.postMessage({ number, abort: true }));
      this.worker.postMessage({ number, call });
    });
  }

  /** Ends the worker and frees its memory. It starts again when needed. */
  stop(reason = 'The translation engine was stopped.'): void {
    this.worker?.terminate();
    this.worker = undefined;
    for (const call of this.pending.values()) call.reject(new Error(reason));
    this.pending.clear();
  }

  installed(): Promise<InstalledModel[]> {
    return this.call({ action: 'list' }) as Promise<InstalledModel[]>;
  }

  /** The models that can be used: offered by the server or already installed. Also works offline. */
  async catalogue(): Promise<Catalogue> {
    const installed = (await this.installed()).map((m) => m.info);
    let offered: ModelInfo[] = [];
    try {
      const response = await fetch(`${this.server}index.json`, { cache: 'no-cache' });
      if (response.ok) offered = (await response.json()) as ModelInfo[];
    } catch {
      // offline, or no models published
    }
    return new Catalogue([...installed, ...offered]);
  }

  /** Downloads models. The progress goes from 0 to 1. Cancelling leaves nothing half-finished behind. */
  async install(models: ModelInfo[], onProgress: (part: number) => void = () => {}, signal?: AbortSignal): Promise<void> {
    const sizes = models.map(downloadSize);
    const total = sizes.reduce((a, b) => a + b, 0);
    let finished = 0;
    for (const [i, model] of models.entries()) {
      await this.call({ action: 'install', model, server: this.server }, (bytes) => onProgress((finished + bytes) / total), signal);
      finished += sizes[i]!;
      onProgress(finished / total);
    }
  }

  remove(id: string): Promise<void> {
    return this.call({ action: 'remove', id }) as Promise<void>;
  }

  /** Translates without the label rules: use it with the Translator of core/rules.ts. */
  readonly translate: RawTranslate = (text, source, target, short) =>
    this.call({ action: 'translate', text, source, target, short }) as Promise<string>;
}

/** Asks the browser not to delete the models when storage gets low. Some browsers ask the user, some refuse. */
export async function keepStorage(): Promise<boolean> {
  return (await navigator.storage.persisted()) || navigator.storage.persist();
}
