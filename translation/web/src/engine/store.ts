/**
 * Downloads translation models and keeps them in the private file storage of the browser (OPFS).
 * Runs in the worker, because only workers can write there in all browsers.
 *
 * models/<id>/<type>-<checksum>   the unpacked files
 * models/<id>/installed.json      written last, so an interrupted download never counts as installed
 */
import { modelId } from '../core/models.ts';
import type { FileType, ModelInfo } from '../core/types.ts';

const MANIFEST = 'installed.json';

export interface InstalledModel {
  id: string;
  info: ModelInfo;
  size: number; // stored bytes
}

interface Manifest {
  info: ModelInfo;
  files: { type: FileType; name: string; size: number }[];
}

const isMissing = (error: unknown) => error instanceof DOMException && error.name === 'NotFoundError';

async function modelsFolder(): Promise<FileSystemDirectoryHandle> {
  const root = await navigator.storage.getDirectory();
  return root.getDirectoryHandle('models', { create: true });
}

async function readFile(folder: FileSystemDirectoryHandle, name: string): Promise<ArrayBuffer> {
  return (await (await folder.getFileHandle(name)).getFile()).arrayBuffer();
}

async function writeFile(folder: FileSystemDirectoryHandle, name: string, data: Uint8Array): Promise<void> {
  const file = await (await folder.getFileHandle(name, { create: true })).createSyncAccessHandle();
  try {
    file.truncate(0);
    if (file.write(data, { at: 0 }) !== data.byteLength) throw new DOMException('', 'QuotaExceededError');
    file.flush();
  } finally {
    file.close();
  }
}

/** The manifest if the model is complete, otherwise null. */
async function readManifest(folder: FileSystemDirectoryHandle): Promise<Manifest | null> {
  try {
    const manifest = JSON.parse(new TextDecoder().decode(await readFile(folder, MANIFEST))) as Manifest;
    for (const { name, size } of manifest.files) {
      if ((await (await folder.getFileHandle(name)).getFile()).size !== size) return null;
    }
    return manifest;
  } catch (error) {
    if (isMissing(error) || error instanceof SyntaxError) return null;
    throw error;
  }
}

export async function installedModels(): Promise<InstalledModel[]> {
  const result: InstalledModel[] = [];
  for await (const [id, folder] of (await modelsFolder()).entries()) {
    const manifest = folder.kind === 'directory' ? await readManifest(folder as FileSystemDirectoryHandle) : null;
    if (!manifest) continue;
    result.push({
      id,
      info: manifest.info,
      size: manifest.files.reduce((sum, f) => sum + f.size, 0),
    });
  }
  return result.sort((a, b) => (a.id < b.id ? -1 : 1));
}

/** Unpacks gzip data. */
export async function unpack(data: Uint8Array<ArrayBuffer>): Promise<Uint8Array<ArrayBuffer>> {
  const stream = new Blob([data]).stream().pipeThrough(new DecompressionStream('gzip'));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

async function download(url: string, size: number, sha256: string, onBytes: (count: number) => void, signal: AbortSignal) {
  let response: Response;
  try {
    response = await fetch(url, { signal, cache: 'no-store', credentials: 'omit', referrerPolicy: 'no-referrer' });
  } catch (error) {
    if (signal.aborted) throw error;
    throw new Error('The model can’t be downloaded. Please check the internet connection.', { cause: error });
  }
  if (!response.ok || !response.body) throw new Error(`The model can’t be downloaded (error ${response.status}).`);
  const data = new Uint8Array(size);
  let done = 0;
  const reader = response.body.getReader();
  for (;;) {
    const { done: finished, value } = await reader.read();
    if (finished) break;
    if (done + value.length > size) throw new Error('The downloaded model is damaged. Please try again.');
    data.set(value, done);
    done += value.length;
    onBytes(value.length);
  }
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', data));
  const hex = [...digest].map((b) => b.toString(16).padStart(2, '0')).join('');
  if (done !== size || hex !== sha256) throw new Error('The downloaded model is damaged. Please try again.');
  return data;
}

async function downloadModel(id: string, model: ModelInfo, server: string, onBytes: (count: number) => void, signal: AbortSignal) {
  const models = await modelsFolder();
  const present = await models.getDirectoryHandle(id).then(readManifest, () => null);
  if (present?.info.version === model.version) return;
  const folder = await models.getDirectoryHandle(id, { create: true });
  const files: Manifest['files'] = [];
  try {
    for (const [type, file] of Object.entries(model.files) as [FileType, NonNullable<ModelInfo['files'][FileType]>][]) {
      const packed = await download(server + file.path, file.size, file.sha256, onBytes, signal);
      const data = await unpack(packed);
      if (data.length !== file.unpackedSize) throw new Error('The downloaded model is damaged. Please try again.');
      signal.throwIfAborted();
      const name = `${type}-${file.sha256.slice(0, 16)}`;
      await writeFile(folder, name, data);
      files.push({ type, name, size: data.length });
    }
    const manifest: Manifest = { info: model, files };
    await writeFile(folder, MANIFEST, new TextEncoder().encode(JSON.stringify(manifest)));
  } catch (error) {
    // an older version stays usable, otherwise nothing is left behind
    const keep = new Set(present ? [MANIFEST, ...present.files.map((f) => f.name)] : []);
    await removeOthers(folder, keep);
    if (!present) await models.removeEntry(id, { recursive: true });
    if (error instanceof DOMException && error.name === 'QuotaExceededError') {
      throw new Error('There is not enough free storage for this model.', { cause: error });
    }
    throw error;
  }
  await removeOthers(folder, new Set([MANIFEST, ...files.map((f) => f.name)]));
}

async function removeOthers(folder: FileSystemDirectoryHandle, keep: Set<string>): Promise<void> {
  const names: string[] = [];
  for await (const name of folder.keys()) if (!keep.has(name)) names.push(name);
  for (const name of names) await folder.removeEntry(name);
}

/** Only one tab at a time may change a model. */
const locked = <T>(id: string, task: () => Promise<T>, signal?: AbortSignal): Promise<T> =>
  navigator.locks.request(`model-${id}`, signal ? { signal } : {}, task) as Promise<T>;

export function installModel(model: ModelInfo, server: string, onBytes: (count: number) => void, signal: AbortSignal) {
  const id = modelId(model.source, model.target);
  return locked(id, () => downloadModel(id, model, server, onBytes, signal), signal);
}

export function removeModel(id: string): Promise<void> {
  return locked(id, async () => {
    try {
      await (await modelsFolder()).removeEntry(id, { recursive: true });
    } catch (error) {
      if (!isMissing(error)) throw error;
    }
  });
}

/** Reads the files of an installed model, or returns null if it is not installed (any more). */
export async function readModel(id: string): Promise<{ info: ModelInfo; files: Map<FileType, ArrayBuffer> } | null> {
  try {
    const folder = await (await modelsFolder()).getDirectoryHandle(id);
    const manifest = await readManifest(folder);
    if (!manifest) return null;
    const files = new Map<FileType, ArrayBuffer>();
    for (const { type, name } of manifest.files) files.set(type, await readFile(folder, name));
    return { info: manifest.info, files };
  } catch (error) {
    if (isMissing(error)) return null;
    throw error;
  }
}
