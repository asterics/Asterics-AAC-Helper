/** The parts of the engine that this app uses. */
interface Deletable {
  delete(): void;
}
export interface AlignedMemory extends Deletable {
  getByteArrayView(): Uint8Array;
}
export interface List<T> extends Deletable {
  push_back(item: T): void;
  size(): number;
  get(index: number): T;
}
export interface TranslationModel extends Deletable {
  readonly __model?: never;
}
export interface Response extends Deletable {
  getTranslatedText(): string;
}
export interface Bergamot {
  AlignedMemory: new (size: number, alignment: number) => AlignedMemory;
  AlignedMemoryList: new () => List<AlignedMemory>;
  VectorString: new () => List<string>;
  VectorResponseOptions: new () => List<{ qualityScores: boolean; alignment: boolean; html: boolean }>;
  BlockingService: new (config: { cacheSize: number }) => {
    translate(model: TranslationModel, texts: List<string>, options: List<object>): List<Response>;
  };
  TranslationModel: new (
    source: string, target: string, config: string, model: AlignedMemory, lex: AlignedMemory,
    vocabs: List<AlignedMemory>, quality: null,
  ) => TranslationModel;
}
export default function loadBergamot(options: {
  INITIAL_MEMORY: number;
  wasmBinary: ArrayBuffer | Uint8Array;
  print?(message: string): void;
  onAbort(reason?: unknown): void;
  onRuntimeInitialized(): void;
}): Bergamot;
