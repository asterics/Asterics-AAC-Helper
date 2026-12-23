/** Worker: manages the stored models and translates single texts. See client.ts for the other side. */
import { modelId } from '../core/models.ts';
import { Engine } from './bergamot.ts';
import type { Call, Reply } from './protocol.ts';
import { installedModels, installModel, readModel, removeModel } from './store.ts';
import type { TranslationModel } from './vendor/bergamot-translator.js';

/** A wider search avoids many errors with single words, but only helps in the step into English. */
const BEAM_SHORT_TO_ENGLISH = 4;
/** One language pair needs up to three: into English for labels and for sentences, and from English. */
const MAX_LOADED = 3;

let engine: Promise<Engine> | undefined;
const loaded = new Map<string, { id: string; model: TranslationModel }>(); // most recently used last
const running = new Map<number, AbortController>();

function unload(id?: string): void {
  for (const [key, entry] of loaded) {
    if (id !== undefined && entry.id !== id) continue;
    entry.model.delete();
    loaded.delete(key);
  }
}

async function getModel(id: string, beamSize: number): Promise<TranslationModel> {
  const key = `${id} ${beamSize}`;
  let entry = loaded.get(key);
  if (!entry) {
    const stored = await readModel(id);
    if (!stored) throw new Error('A language model is missing. Please install it again.');
    engine ??= Engine.load();
    engine.catch(() => (engine = undefined)); // try again next time
    const started = await engine;
    while (loaded.size >= MAX_LOADED) {
      const [oldest, old] = loaded.entries().next().value!;
      old.model.delete();
      loaded.delete(oldest);
    }
    entry = { id, model: started.createModel(stored.info, stored.files, beamSize) };
  }
  loaded.delete(key);
  loaded.set(key, entry);
  return entry.model;
}

async function step(text: string, source: string, target: string, short: boolean): Promise<string> {
  const beamSize = short && target === 'en' ? BEAM_SHORT_TO_ENGLISH : 1;
  const model = await getModel(modelId(source, target), beamSize);
  return (await engine!).translate(model, text);
}

async function handle(call: Call, number: number): Promise<unknown> {
  switch (call.action) {
    case 'list':
      return installedModels();
    case 'install': {
      const abort = new AbortController();
      running.set(number, abort);
      let bytes = 0;
      let reported = 0;
      try {
        await installModel(call.model, call.server, (count) => {
          bytes += count;
          if (performance.now() - reported < 100) return;
          reported = performance.now();
          post({ number, progress: bytes });
        }, abort.signal);
      } finally {
        running.delete(number);
      }
      queue = queue.then(() => unload(modelId(call.model.source, call.model.target))); // use the new version from now on
      return undefined;
    }
    case 'remove':
      await enqueue(async () => unload(call.id));
      return removeModel(call.id);
    case 'translate':
      return enqueue(async () => {
        const { text, source, target, short } = call;
        if (source === 'en' || target === 'en') return step(text, source, target, short);
        return step(await step(text, source, 'en', short), 'en', target, short);
      });
  }
}

/** Translations run one after the other, so that no model is removed while it is used. */
let queue: Promise<unknown> = Promise.resolve();
function enqueue<T>(task: () => Promise<T>): Promise<T> {
  const result = queue.then(task);
  queue = result.catch(() => {});
  return result;
}

const post = (reply: Reply) => self.postMessage(reply);

self.onmessage = async ({ data }: MessageEvent<{ number: number; call?: Call; abort?: true }>) => {
  const { number, call } = data;
  if (!call) {
    running.get(number)?.abort();
    return;
  }
  try {
    post({ number, result: await handle(call, number) });
  } catch (error) {
    const aborted = error instanceof DOMException && error.name === 'AbortError';
    if (!aborted) console.error(error);
    post({ number, error: error instanceof Error ? error.message : String(error), aborted });
  }
};
