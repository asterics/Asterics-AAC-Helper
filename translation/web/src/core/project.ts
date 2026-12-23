/** An opened file with the chosen languages and the state of every translation. Has no browser functions. */
import { findSuspicious } from './checks.ts';
import { chooseSource, type Entry, GridFile } from './gridfile.ts';
import type { Translation } from './rules.ts';

export type State = 'missing' | 'new' | 'failed' | 'check' | 'available';
export type Filter = 'all' | Exclude<State, 'available'>;

export interface Status {
  state: State;
  label: string;
  /** why a person should look at it, or empty */
  reason: string;
}

export interface Job {
  entry: Entry;
  source: string;
  target: string;
  text: string;
}

/** What happened to one translation since the file was opened. */
interface Mark {
  how?: 'Translated' | 'Edited';
  doubt?: string;
  error?: string;
  english?: string | undefined;
}

/** Everything that is needed to continue later. Contains only simple values. */
export interface Snapshot {
  name: string;
  content: string;
  source: string;
  targets: [lang: string, on: boolean][];
  marks: [entry: number, lang: string, mark: Mark][];
}

/** The entries that are found again when the file is read: those with a text. */
const readable = (file: GridFile) => file.entries.filter((entry) => entry.languages().length);

export class Project {
  readonly file: GridFile;
  name: string;
  unsaved = false;
  source: string;
  /** all languages to translate into -> ticked */
  readonly targets = new Map<string, boolean>();
  private readonly marks = new Map<Entry, Map<string, Mark>>();
  private checks = new Map<Entry, string>();
  private checked = ''; // language of the checks

  /** @param supported whether there is a model, only such languages are ticked at the start */
  constructor(file: GridFile, name: string, supported: (source: string, target: string) => boolean) {
    this.file = file;
    this.name = name;
    this.source = file.bestSource();
    const coverage = file.coverage();
    for (const [lang, count] of coverage) {
      if (lang === this.source) continue;
      this.targets.set(lang, count < coverage.get(this.source)! && supported(this.source, lang));
    }
  }

  snapshot(): Snapshot {
    return {
      name: this.name, content: this.file.serialize(), source: this.source, targets: [...this.targets],
      marks: readable(this.file).flatMap((entry, i) =>
        [...(this.marks.get(entry) ?? [])].map(([lang, mark]): Snapshot['marks'][number] => [i, lang, { ...mark }])),
    };
  }

  static restore({ name, content, source, targets, marks }: Snapshot): Project {
    const project = new Project(new GridFile(content), name, () => false);
    project.source = source;
    project.targets.clear();
    for (const [lang, on] of targets) project.targets.set(lang, on);
    for (const [i, lang, mark] of marks) project.mark(project.file.entries[i]!, lang, mark);
    project.unsaved = true;
    return project;
  }

  get selectedTargets(): string[] {
    return [...this.targets].filter(([, on]) => on).map(([lang]) => lang);
  }

  setSource(source: string): void {
    this.source = source;
    for (const lang of this.file.coverage().keys()) if (!this.targets.has(lang)) this.targets.set(lang, false);
    this.targets.delete(source);
  }

  /** The texts to translate: only the missing ones, or all with "replace". */
  jobs(targets = this.selectedTargets, replace = false, entries = this.file.entries): Job[] {
    const jobs: Job[] = [];
    for (const target of targets) {
      for (const entry of entries) {
        if (entry.get(target).trim() && !replace) continue;
        const { lang, text } = chooseSource(entry, this.source);
        if (text.trim() && lang !== target) jobs.push({ entry, source: lang, target, text });
      }
    }
    return jobs;
  }

  private mark(entry: Entry, lang: string, mark: Mark): void {
    const marks = this.marks.get(entry) ?? new Map<string, Mark>();
    this.marks.set(entry, marks.set(lang, mark));
  }

  setTranslated({ entry, target }: Job, { text, doubt, english }: Translation): void {
    entry.set(target, text);
    this.mark(entry, target, { how: 'Translated', doubt, english });
    this.unsaved = true;
  }

  /** A failed translation keeps the text that was there before. */
  setFailed({ entry, target }: Job, error: string): void {
    this.mark(entry, target, { ...this.marks.get(entry)?.get(target), error });
  }

  /** Returns false if nothing changed. */
  edit(entry: Entry, lang: string, text: string): boolean {
    if (text === entry.get(lang)) return false;
    entry.set(lang, text);
    this.mark(entry, lang, { how: 'Edited' });
    this.unsaved = true;
    return true;
  }

  /** Must be called after changes, before the status of a language is shown. */
  updateChecks(target: string): void {
    const { entries } = this.file;
    this.checked = target;
    this.checks = new Map([...findSuspicious(entries, this.source, target, (e) => this.marks.get(e)?.get(target)?.english ?? '')]
      .map(([i, reason]) => [entries[i]!, reason]));
  }

  status(entry: Entry, lang: string): Status {
    const mark = this.marks.get(entry)?.get(lang);
    if (mark?.error) return { state: 'failed', label: 'Failed', reason: mark.error };
    if (!entry.get(lang).trim()) return { state: 'missing', label: 'Missing', reason: '' };
    const reason = mark?.doubt || (this.checked === lang && this.checks.get(entry)) || '';
    if (reason) return { state: 'check', label: 'Please check', reason };
    if (mark?.how) return { state: 'new', label: mark.how, reason: '' };
    return { state: 'available', label: 'Available', reason: '' };
  }

  matches(entry: Entry, lang: string, filter: Filter): boolean {
    if (filter === 'all') return true;
    // doubtful translations are listed here as well
    if (filter === 'new') return Boolean(this.marks.get(entry)?.get(lang)?.how);
    return this.status(entry, lang).state === filter;
  }

  removeLanguages(langs: string[]): void {
    this.file.removeLanguages(langs);
    for (const lang of langs) {
      this.targets.delete(lang);
      for (const marks of this.marks.values()) marks.delete(lang);
    }
    if (langs.includes(this.source)) this.setSource(this.file.bestSource());
    this.unsaved = true;
  }

  /** "school.grd" -> "school.translated.grd" */
  get saveName(): string {
    const base = this.name.replace(/\.(grd|json)$/i, '');
    return `${base}${/\.translated$/i.test(base) ? '' : '.translated'}.grd`;
  }
}
