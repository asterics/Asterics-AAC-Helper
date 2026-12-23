/** Plain page to try out the core and the engine, e.g. on a tablet. Will be replaced by the user interface. */
import { chooseSource, GridFile } from './core/gridfile.ts';
import { languageLabel } from './core/languages.ts';
import { Catalogue, downloadSize } from './core/models.ts';
import { findSuspicious, Translator } from './core/rules.ts';
import type { ModelInfo } from './core/types.ts';
import { keepStorage, OfflineEngine } from './engine/client.ts';

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const source = $<HTMLSelectElement>('source');
const target = $<HTMLSelectElement>('target');
const texts = $<HTMLTextAreaElement>('texts');
const status = $('status');
const install = $<HTMLButtonElement>('install');
const translate = $<HTMLButtonElement>('translate');
const mega = (bytes: number) => `${(bytes / 1e6).toFixed(0)} MB`;

// ?models=https://… uses another server for the models
const engine = new OfflineEngine(new URLSearchParams(location.search).get('models') ?? undefined);
const translator = new Translator(engine.translate);
let file: GridFile | undefined;
let fileName = '';
let missing: ModelInfo[] = [];
let catalogue = new Catalogue([]);

function fill(select: HTMLSelectElement, codes: string[], selected: string) {
  const options = codes.map((c) => new Option(languageLabel(c), c, false, c === selected));
  select.replaceChildren(...options.sort((a, b) => a.text.localeCompare(b.text)));
}

async function refresh() {
  const installed = await engine.installed();
  let note = '';
  try {
    const present = new Set(installed.map((m) => m.id));
    missing = catalogue.needed(source.value, target.value).filter((id) => !present.has(id)).map((id) => catalogue.find(id)!);
  } catch (error) {
    missing = [];
    note = (error as Error).message;
  }
  const size = missing.reduce((sum, m) => sum + downloadSize(m), 0);
  install.hidden = !missing.length;
  install.textContent = `Download models (${mega(size)})`;
  translate.disabled = Boolean(missing.length || note);
  const stored = installed.reduce((sum, m) => sum + m.size, 0);
  status.textContent = note || `Installed: ${installed.map((m) => m.id).join(', ') || 'nothing'} (${mega(stored)})`;
}

/** Runs a task with disabled controls and shows errors. */
async function busy(task: () => Promise<string | void>) {
  const controls = [source, target, install, translate, $<HTMLButtonElement>('remove'), $<HTMLInputElement>('file')];
  for (const c of controls) c.disabled = true;
  let message: string | void;
  try {
    message = await task();
  } catch (error) {
    message = (error as Error).name === 'AbortError' ? 'Cancelled.' : `Error: ${(error as Error).message}`;
  }
  for (const c of controls) c.disabled = false;
  await refresh();
  if (message) status.textContent = message;
}

install.onclick = () => busy(async () => {
  const abort = new AbortController();
  const progress = $<HTMLProgressElement>('progress');
  const cancel = $('cancel');
  cancel.onclick = () => abort.abort();
  progress.hidden = cancel.hidden = false;
  status.textContent = 'Downloading…';
  try {
    void keepStorage(); // don't wait: the browser may ask the user
    await engine.install(missing, (part) => (progress.value = part), abort.signal);
    return 'Models installed.';
  } finally {
    progress.hidden = cancel.hidden = true;
  }
});

$('remove').onclick = () => busy(async () => {
  for (const { id } of await engine.installed()) await engine.remove(id);
});

$<HTMLInputElement>('file').onchange = async (event) => {
  const chosen = (event.target as HTMLInputElement).files?.[0];
  if (!chosen) return;
  try {
    file = new GridFile(await chosen.text());
    fileName = chosen.name;
    if (catalogue.languages('source').includes(file.bestSource())) source.value = file.bestSource();
    texts.value = '';
    await refresh();
    const coverage = [...file.coverage()].map(([lang, count]) => `${languageLabel(lang)} ${count}`).join(', ');
    status.textContent = `${file.gridCount} grids, ${file.entries.length} texts: ${coverage}`;
  } catch (error) {
    status.textContent = `Error: ${(error as Error).message}`;
  }
};

translate.onclick = () => busy(async () => {
  const [from, to] = [source.value, target.value];
  const lines = texts.value.split('\n').filter((t) => t.trim());
  const jobs = lines.length ? lines.map((text) => ({ text, lang: from, entry: undefined, row: -1 }))
    : (file?.entries ?? []).flatMap((entry, row) => (entry.get(to) ? [] : [{ ...chooseSource(entry, from), entry, row }]));
  const results: { row: number; text: string; translation: string; doubt: string }[] = [];
  const start = performance.now();
  let failed = 0;
  for (const { text, lang, entry, row } of jobs) {
    try {
      const { text: translation, doubt } = await translator.translate(text, lang, to);
      entry?.set(to, translation);
      results.push({ row, text, translation, doubt });
    } catch (error) {
      failed++;
      results.push({ row, text, translation: '', doubt: (error as Error).message });
    }
    if (results.length % 20 === 0) status.textContent = `${results.length} of ${jobs.length}…`;
  }
  const seconds = ((performance.now() - start) / 1000).toFixed(1);
  const checks = file && !lines.length ? findSuspicious(file.entries, from, to) : new Map<number, string>();
  $('results').replaceChildren(...results.map(({ row, text, translation, doubt }) => {
    const tr = document.createElement('tr');
    for (const value of [text, translation, doubt || checks.get(row) || '']) tr.insertCell().textContent = value;
    tr.cells[2]!.className = 'doubt';
    return tr;
  }));
  $('save').hidden = !file;
  return `${results.length - failed} texts translated, ${failed} failed, ${seconds} s.`;
});

$('save').onclick = () => {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([file!.serialize()], { type: 'application/json' }));
  link.download = fileName.replace(/(\.grd)?$/i, '.translated.grd');
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
};

source.onchange = target.onchange = () => void refresh();
void busy(async () => {
  catalogue = await engine.catalogue();
  fill(source, catalogue.languages('source'), 'de');
  fill(target, catalogue.languages('target'), 'sq');
});
