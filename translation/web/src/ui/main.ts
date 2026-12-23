/** The user interface. Same functions and texts as the desktop app (gridtranslate/app.py). */
import { GridFile } from '../core/gridfile.ts';
import { canonical, languageLabel, languageName } from '../core/languages.ts';
import { Catalogue, downloadSize } from '../core/models.ts';
import { type Job, Project } from '../core/project.ts';
import { Translator } from '../core/rules.ts';
import type { ModelInfo } from '../core/types.ts';
import { keepStorage, OfflineEngine } from '../engine/client.ts';
import type { InstalledModel } from '../engine/store.ts';
import { startPwa } from '../pwa/pwa.ts';
import { Autosave, type SavedWork } from './autosave.ts';
import { ask, askLanguagesToRemove, tell } from './dialogs.ts';
import { $, fillSelect, h, megabytes, plural } from './dom.ts';
import { showModels } from './modelpage.ts';
import { TextTable } from './table.ts';

const button = (id: string) => $<HTMLButtonElement>(id);
const select = (id: string) => $<HTMLSelectElement>(id);
const replace = $<HTMLInputElement>('replace');

// The models are next to the app, or at the address VITE_MODELS (see README). ?models=https://… is for trying another one.
const engine = new OfflineEngine(new URLSearchParams(location.search).get('models') || import.meta.env.VITE_MODELS || undefined);
let translator = new Translator(engine.translate);
let catalogue = new Catalogue([]);
let installed = new Map<string, InstalledModel>();
let problem = ''; // why the engine can't be used in this browser
let project: Project | undefined;
let busy: '' | 'translate' | 'models' = '';
let page: 'translate' | 'models' = 'translate';
let missing: ModelInfo[] = [];
let stop = new AbortController();
const table = new TextTable((edited) => (edited ? refresh() : updateAgain()));

const autosave = new Autosave(
  () => (project?.unsaved ? { view: table.target, snapshot: project.snapshot() } : undefined),
  () => {
    if (saveWarned) return;
    saveWarned = true;
    showBar('bad', 'Your work can’t be stored automatically in this browser. Please save it as a file regularly.');
  },
);
let saveWarned = false;

// ---------- messages ----------

function showBar(kind: '' | 'good' | 'bad', text: string, progress?: number): void {
  $('bar').hidden = !text;
  $('bar').className = kind;
  $('message').textContent = text;
  const running = progress !== undefined;
  $('progress').hidden = $('stop').hidden = !running;
  $('close').hidden = running;
  if (running) $<HTMLProgressElement>('progress').value = progress;
}

const errorText = (error: unknown) => (error instanceof Error ? error.message : String(error));

// ---------- models ----------

async function loadModels(): Promise<void> {
  try {
    if (!isSecureContext) throw new Error('Translating needs a secure address (https://).');
    if (!navigator.storage?.getDirectory) throw new Error('This browser is too old for translating. Please update it.');
    catalogue = await engine.catalogue();
    installed = new Map((await engine.installed()).map((m) => [m.id, m]));
    problem = '';
  } catch (error) {
    problem = error instanceof DOMException && error.name === 'SecurityError'
      ? 'This browser doesn’t allow storing models, perhaps because of a private window.' : errorText(error);
  }
}
const modelsLoaded = loadModels();

async function changeModels(task: () => Promise<string>): Promise<void> {
  if (busy) return;
  busy = 'models';
  stop = new AbortController();
  refresh();
  let kind: 'good' | 'bad' = 'good';
  let message: string;
  try {
    message = await task();
  } catch (error) {
    const cancelled = (error as Error).name === 'AbortError';
    [kind, message] = cancelled ? ['good', 'Download cancelled.'] : ['bad', errorText(error)];
  }
  await loadModels();
  busy = '';
  showBar(kind, message);
  refresh();
}

const install = (models: ModelInfo[]) => changeModels(async () => {
  const total = models.reduce((sum, m) => sum + downloadSize(m), 0);
  const show = (part: number) => showBar('', `Downloading models: ${Math.round((part * total) / 1e6)} of ${megabytes(total)}`, part);
  show(0);
  keepStorage().catch(() => {}); // not awaited: some browsers ask the user
  await engine.install(models, show, stop.signal);
  translator = new Translator(engine.translate); // forget results of an older model
  return 'The models are ready. From now on they work offline.';
});

const removeModel = (id: string) => changeModels(async () => {
  await engine.remove(id);
  return 'The model was removed.';
});

// ---------- file ----------

async function confirmDiscard(): Promise<boolean> {
  if (!project?.unsaved) return true;
  const answer = await ask('Unsaved changes', 'Do you want to save your changes first?', [['save', 'Save'], ['discard', 'Don’t save']]);
  if (answer === 'save') save();
  return answer !== '';
}

async function openFile(file: File): Promise<void> {
  if (busy || $<HTMLDialogElement>('dialog').open || !(await confirmDiscard())) return;
  let grid: GridFile;
  try {
    grid = new GridFile(await file.text());
  } catch (error) {
    await tell('The file can’t be opened', `${file.name}: ${errorText(error)}`);
    return;
  }
  if (!grid.entries.length) {
    await tell('Nothing to translate', 'This file contains no texts.');
    return;
  }
  await modelsLoaded;
  autosave.clear();
  startProject(new Project(grid, file.name, (from, to) => catalogue.supports(from, to)));
}

function startProject(opened: Project, view = ''): void {
  project = opened;
  table.selected.clear();
  replace.checked = false;
  showBar('', '');
  showPage('translate');
  showTexts(view);
}

/** Lists the work of pages that were closed before it was saved. */
async function showClosedWork(): Promise<void> {
  const works = await autosave.closed();
  $('closed-work').hidden = !works.length;
  const time = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });
  $('closed-list').replaceChildren(...works.map((work) => h('li', {},
    h('span', {}, `${work.snapshot.name}, ${time.format(work.time)}`),
    h('button', { className: 'primary', onclick: () => continueWork(work) }, 'Continue'),
    h('button', { onclick: () => discardWork(work) }, 'Delete'))));
}

async function continueWork(work: SavedWork): Promise<void> {
  if (busy || project) return;
  if (!(await autosave.take(work))) {
    await tell('Already open', 'This work was opened in another tab or window.');
    return showClosedWork();
  }
  await modelsLoaded;
  startProject(Project.restore(work.snapshot), work.view);
}

async function discardWork(work: SavedWork): Promise<void> {
  const text = `The unsaved changes in ${work.snapshot.name} will be deleted. This can’t be undone.`;
  if (!(await ask('Delete unsaved work?', text, [['delete', 'Delete']]))) return;
  await autosave.discard(work);
  await showClosedWork();
}

function chooseFile(): void {
  if (busy) return;
  const input = $<HTMLInputElement>('file');
  input.value = ''; // so that the same file can be chosen again
  input.click();
}

function save(): void {
  if (!project || busy) return;
  const name = project.saveName;
  const url = URL.createObjectURL(new Blob([project.file.serialize()], { type: 'application/octet-stream' }));
  h('a', { href: url, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
  project.unsaved = false;
  autosave.clear();
  showBar('good', `Saved as ${name} in your downloads. You can now restore this file in AsTeRICS Grid.`);
  refresh();
}

// ---------- languages ----------

/** Shows the texts in the chosen language, or in the first ticked one. */
function showTexts(target = table.target): void {
  if (!project) return;
  if (!project.targets.has(target)) target = project.selectedTargets[0] ?? [...project.targets.keys()][0] ?? '';
  table.show(project, target);
  refresh();
}

function updateTargets(current: Project): void {
  const coverage = current.file.coverage();
  const total = current.file.entries.length;
  const list = $('targets');
  const available = (lang: string) => Boolean(problem) || catalogue.supports(current.source, lang);
  const langs = [...current.targets.keys()].sort((a, b) => Number(available(b)) - Number(available(a)));
  // rebuilt only if the languages changed, otherwise the keyboard focus would get lost
  if (list.dataset.langs !== langs.join() || !list.childElementCount) {
    list.dataset.langs = langs.join();
    list.replaceChildren(...langs.map((lang) => h('li', {}, h('label', { className: 'check' },
      h('input', { type: 'checkbox', value: lang }), h('span', {}, languageLabel(lang)),
      h('small'), h('progress')))));
  }
  for (const item of list.children) {
    const box = item.querySelector('input')!;
    const count = coverage.get(box.value) ?? 0;
    const usable = available(box.value);
    box.checked = current.targets.get(box.value)!;
    box.disabled = busy !== '' || (!usable && !box.checked);
    item.querySelector('small')!.textContent = `${count} of ${total}${usable ? '' : ' · no offline model'}`;
    const bar = item.querySelector('progress')!;
    bar.max = total;
    bar.value = count;
    bar.setAttribute('aria-label', `${count} of ${total} texts available`);
  }
}

function setAllTargets(on: boolean): void {
  for (const lang of project!.targets.keys()) project!.targets.set(lang, on && catalogue.supports(project!.source, lang));
  refresh();
}

async function removeLanguages(): Promise<void> {
  const langs = await askLanguagesToRemove(project!.file);
  if (!langs.length) return;
  project!.removeLanguages(langs);
  table.selected.clear();
  showBar('good', `Removed from the file: ${langs.map(languageName).join(', ')}. Use “Save” to keep this change.`);
  showTexts();
}

// ---------- translating ----------

/** The models for these texts that still have to be downloaded, and the texts without any model. */
function check(jobs: Job[]): { missing: ModelInfo[]; unsupported: Job[] } {
  const pairs = new Map<string, boolean>();
  const ids = new Set<string>();
  const unsupported = jobs.filter(({ source, target }) => {
    const pair = `${source} ${target}`;
    if (!pairs.has(pair)) {
      pairs.set(pair, catalogue.supports(source, target));
      if (pairs.get(pair)) for (const id of catalogue.needed(source, target)) ids.add(id);
    }
    return !pairs.get(pair);
  });
  return { missing: [...ids].filter((id) => !installed.has(id)).map((id) => catalogue.find(id)!), unsupported };
}

async function translate(jobs: Job[]): Promise<void> {
  if (!project || busy) return;
  const existing = jobs.filter(({ entry, target }) => entry.get(target).trim()).length;
  if (existing && !(await ask('Replace existing translations',
    `${plural(existing, 'existing translation')} will be replaced, including corrections made by hand. Continue?`, [['yes', 'Replace']]))) return;
  busy = 'translate';
  stop = new AbortController();
  table.lock(true);
  refresh();
  let done = 0;
  let failed = 0;
  let lastFailure = '';
  for (const job of jobs) {
    if (stop.signal.aborted) break;
    if (done % 5 === 0) showBar('', `Translating into ${languageName(job.target)}: ${done} of ${jobs.length}`, done / jobs.length);
    try {
      catalogue.needed(job.source, job.target); // throws if there is no model
      project.setTranslated(job, await translator.translate(job.text, job.source, job.target));
    } catch (error) {
      failed++;
      lastFailure = errorText(error);
      project.setFailed(job, lastFailure);
    }
    done++;
    table.refreshEntry(job.entry, job.target);
    autosave.changed();
  }
  busy = '';
  table.lock(false);
  table.refresh();
  const doubtful = project.file.entries.filter((e) => project!.status(e, table.target).state === 'check').length;
  const parts = [`${stop.signal.aborted ? 'Stopped. ' : ''}${plural(done - failed, 'text')} translated.`];
  if (failed) parts.push(`${failed} failed${failed === done ? `: ${lastFailure}` : ', see the filter “Failed”.'}`);
  if (doubtful) parts.push(`${doubtful} in ${languageName(table.target)} should be checked, see the filter “Please check”.`);
  showBar(failed ? 'bad' : 'good', parts.join(' '));
  refresh();
}

// ---------- page ----------

function showPage(name: typeof page): void {
  page = name;
  refresh();
}

function updateAgain(): void {
  const jobs = project && table.target ? project.jobs([table.target], true, [...table.selected]) : [];
  const { missing: needed, unsupported } = check(jobs);
  button('again').disabled = Boolean(busy || problem || !jobs.length || needed.length || unsupported.length === jobs.length);
}

/** Updates everything that depends on the file, the languages and the models. */
function refresh(): void {
  for (const name of ['translate', 'models'] as const) {
    if (name === page) $(`nav-${name}`).setAttribute('aria-current', 'page');
    else $(`nav-${name}`).removeAttribute('aria-current');
  }
  $('start').hidden = page !== 'translate' || Boolean(project);
  $('work').hidden = page !== 'translate' || !project;
  $('models').hidden = page !== 'models';
  button('open').disabled = button('open-start').disabled = busy !== '';
  button('save').disabled = !project || busy !== '';
  if (page === 'models') showModels(catalogue, installed, busy !== '', problem, { install, remove: removeModel });

  document.title = project ? `${project.name}${project.unsaved ? ' *' : ''} – TranslateGrid` : 'TranslateGrid';
  $('file-name').textContent = project ? `${project.name}${project.unsaved ? ' · not saved' : ''}` : '';
  if (!project) return;
  if (project.unsaved) autosave.changed();

  const coverage = project.file.coverage();
  $('file-info').textContent = `${plural(project.file.gridCount, 'grid')} with ${plural(project.file.entries.length, 'text')}`;
  fillSelect(select('source'), [...coverage].map(([lang, n]) => [lang, `${languageLabel(lang)} – ${plural(n, 'text')}`]), project.source);
  updateTargets(project);
  const known = new Set([...project.targets.keys(), project.source].map(canonical));
  const { source } = project;
  const others = catalogue.languages('target').filter((l) => !known.has(l) && catalogue.supports(source, l))
    .sort((a, b) => languageName(a).localeCompare(languageName(b)));
  fillSelect(select('add'), [['', others.length ? 'Add a language…' : 'No more languages available'],
    ...others.map((l): [string, string] => [l, languageLabel(l)])], '');
  fillSelect(select('view'), [...project.targets.keys()].map((l) => [l, languageLabel(l)]), table.target);

  const jobs = project.jobs(undefined, replace.checked);
  const { missing: needed, unsupported } = check(jobs);
  missing = needed;
  const possible = jobs.length - unsupported.length;
  const names = [...new Set(unsupported.map((j) => `${languageName(j.source)} → ${languageName(j.target)}`))].join(', ');
  const service = $('service');
  if (problem) [service.className, service.textContent] = ['bad', problem];
  else if (busy === 'models') [service.className, service.textContent] = ['muted', 'Please wait, the models are being changed…'];
  else if (missing.length) [service.className, service.textContent] = ['warn', 'The language models must be downloaded once. Then the translation works offline.'];
  else if (unsupported.length) [service.className, service.textContent] = ['warn', `No offline model for ${names} (${plural(unsupported.length, 'text')}).`];
  else [service.className, service.textContent] = ['good', '✓ Ready – works offline on this device'];
  const downloading = missing.reduce((sum, m) => sum + downloadSize(m), 0);
  button('install').hidden = !missing.length || busy !== '';
  button('install').textContent = `Download models (${megabytes(downloading)})`;
  button('translate').disabled = Boolean(problem || busy || missing.length || !possible);
  button('translate').textContent = !project.selectedTargets.length ? 'Select a language to translate into'
    : !jobs.length ? 'Nothing is missing' : `Translate ${plural(jobs.length, 'text')}`;

  select('source').disabled = select('add').disabled = replace.disabled = busy !== '';
  button('targets-all').disabled = button('targets-none').disabled = busy !== '';
  button('remove-languages').disabled = busy !== '' || coverage.size < 2;
  updateAgain();
}

$('nav-translate').onclick = () => showPage('translate');
$('nav-models').onclick = () => showPage('models');
$('open').onclick = $('open-start').onclick = chooseFile;
$('save').onclick = save;
$('stop').onclick = () => stop.abort();
$('close').onclick = () => showBar('', '');
$('install').onclick = () => install(missing);
$('translate').onclick = () => translate(project!.jobs(undefined, replace.checked));
$('again').onclick = () => translate(project!.jobs([table.target], true, [...table.selected]));
$('remove-languages').onclick = removeLanguages;
$('targets-all').onclick = () => setAllTargets(true);
$('targets-none').onclick = () => setAllTargets(false);
$('targets').onchange = ({ target }) => {
  const box = target as HTMLInputElement;
  project!.targets.set(box.value, box.checked);
  refresh();
};
replace.onchange = refresh;
select('source').onchange = () => {
  project!.setSource(select('source').value);
  showTexts();
};
select('view').onchange = () => showTexts(select('view').value);
select('add').onchange = () => {
  const lang = select('add').value;
  if (!lang) return;
  project!.targets.set(lang, true);
  showTexts(lang);
};
$<HTMLInputElement>('file').onchange = ({ target }) => {
  const file = (target as HTMLInputElement).files?.[0];
  if (file) void openFile(file);
};

document.addEventListener('dragover', (event) => {
  if (!event.dataTransfer?.types.includes('Files')) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = busy ? 'none' : 'copy';
  document.body.classList.toggle('drop', !busy);
});
document.addEventListener('dragleave', (event) => !event.relatedTarget && document.body.classList.remove('drop'));
document.addEventListener('drop', (event) => {
  if (!event.dataTransfer?.types.includes('Files')) return;
  event.preventDefault();
  document.body.classList.remove('drop');
  const file = event.dataTransfer.files[0];
  if (file) void openFile(file);
});
document.addEventListener('keydown', (event) => {
  if (!(event.ctrlKey || event.metaKey) || event.altKey || event.shiftKey) return;
  const action = { o: chooseFile, s: save }[event.key.toLowerCase()];
  if (!action) return;
  event.preventDefault();
  if ($<HTMLDialogElement>('dialog').open) return;
  (document.activeElement as HTMLElement | null)?.blur(); // finishes an edit
  action();
});
addEventListener('beforeunload', (event) => {
  if (project?.unsaved || busy) event.preventDefault();
});

refresh();
void modelsLoaded.then(refresh);
startPwa(openFile);
showClosedWork().catch((error) => console.warn('No automatic saving:', error));
