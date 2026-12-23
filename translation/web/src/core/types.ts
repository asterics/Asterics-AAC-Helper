export type FileType = 'model' | 'lex' | 'vocab' | 'srcvocab' | 'trgvocab';

export interface ModelFile {
  path: string; // relative to index.json
  size: number; // download, compressed with gzip
  sha256: string; // of the compressed file
  unpackedSize: number;
  name: string;
}

/** A translation model for one direction. One of the two languages is always English. */
export interface ModelInfo {
  source: string;
  target: string;
  version: string; // changes with every new version, without an order
  files: Partial<Record<FileType, ModelFile>>;
}
