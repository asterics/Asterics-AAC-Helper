/** Runs the models with Mozilla's Bergamot engine (WebAssembly). Used in the worker only, because it blocks. */
import type { FileType, ModelInfo } from '../core/types.ts';
import { unpack } from './store.ts';
import loadBergamot, { type AlignedMemory, type Bergamot, type TranslationModel } from './vendor/bergamot-translator.js';
import wasmUrl from './vendor/bergamot-translator.wasm.bin?url';

const ALIGNMENT: Record<FileType, number> = { model: 256, lex: 64, vocab: 64, srcvocab: 64, trgvocab: 64 };

/** Settings of Firefox, except for the beam size. */
const config = (beamSize: number, int8shiftAll: boolean) =>
  Object.entries({
    'beam-size': beamSize,
    normalize: '1.0',
    'word-penalty': 0,
    'max-length-break': 128,
    'mini-batch-words': 1024,
    workspace: 128,
    'max-length-factor': '2.0',
    'skip-cost': true,
    'cpu-threads': 0,
    quiet: true,
    'quiet-translation': true,
    'gemm-precision': int8shiftAll ? 'int8shiftAll' : 'int8shiftAlphaAll',
    alignment: 'soft',
  }).map(([key, value]) => `\n            ${key}: ${value}`).join('') + '\n            ';

export class Engine {
  private readonly bergamot: Bergamot;
  private readonly service: InstanceType<Bergamot['BlockingService']>;

  private constructor(bergamot: Bergamot) {
    this.bergamot = bergamot;
    this.service = new bergamot.BlockingService({ cacheSize: 0 });
  }

  static async load(): Promise<Engine> {
    const response = await fetch(wasmUrl);
    if (!response.ok) throw new Error(`The translation engine can’t be loaded (error ${response.status}).`);
    const wasmBinary = await unpack(new Uint8Array(await response.arrayBuffer()));
    return new Promise((resolve, reject) => {
      const bergamot = loadBergamot({
        INITIAL_MEMORY: 41_943_040,
        wasmBinary,
        print: () => {},
        onAbort: (reason) => reject(new Error('The translation engine can’t be started.', { cause: reason })),
        // "bergamot" is only assigned after this callback
        onRuntimeInitialized: () => void Promise.resolve().then(() => resolve(new Engine(bergamot))).catch(reject),
      });
    });
  }

  createModel(info: ModelInfo, files: Map<FileType, ArrayBuffer>, beamSize: number): TranslationModel {
    const memory = (type: FileType): AlignedMemory => {
      const data = files.get(type)!;
      const aligned = new this.bergamot.AlignedMemory(data.byteLength, ALIGNMENT[type]);
      aligned.getByteArrayView().set(new Uint8Array(data));
      return aligned;
    };
    const vocabs = new this.bergamot.AlignedMemoryList();
    for (const type of files.has('vocab') ? (['vocab'] as const) : (['srcvocab', 'trgvocab'] as const)) {
      vocabs.push_back(memory(type));
    }
    const int8shiftAll = info.files.model?.name.endsWith('intgemm8.bin') ?? false;
    return new this.bergamot.TranslationModel(
      info.source, info.target, config(beamSize, int8shiftAll), memory('model'), memory('lex'), vocabs, null);
  }

  translate(model: TranslationModel, text: string): string {
    const texts = new this.bergamot.VectorString();
    const options = new this.bergamot.VectorResponseOptions();
    texts.push_back(text);
    options.push_back({ qualityScores: false, alignment: true, html: false });
    try {
      const responses = this.service.translate(model, texts, options);
      try {
        return responses.get(0).getTranslatedText();
      } finally {
        responses.delete();
      }
    } finally {
      texts.delete();
      options.delete();
    }
  }
}
