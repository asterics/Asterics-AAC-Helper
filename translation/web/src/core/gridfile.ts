/** Reading, changing and writing AsTeRICS Grid backup files (.grd). Port of gridtranslate/gridfile.py. */
import { isLanguageCode, normalize } from './languages.ts';

type Json = null | boolean | number | string | Json[] | JsonObject;
interface JsonObject {
  [key: string]: Json;
}

/** Keys whose value is a map of translations, e.g. "label": {"de": "Hallo", "en": "Hello"} */
const KIND_NAMES = new Map([
  ['label', 'Label'],
  ['pronunciation', 'Pronunciation'],
  ['speakText', 'Spoken text'],
  ['description', 'Description'],
  ['name', 'Name'],
  ['text', 'Text'],
  ['title', 'Title'],
]);

const isObject = (value: unknown): value is JsonObject =>
  typeof value === 'object' && value !== null && !Array.isArray(value);
const hasText = (value: unknown): value is string => typeof value === 'string' && value.trim() !== '';

/** A text of the file in all its languages. */
export interface Entry {
  readonly kind: string;
  readonly grid: string;
  languages(): string[];
  get(lang: string): string;
  set(lang: string, text: string): void;
  remove(lang: string): void;
}

function isTranslationMap(key: string, value: JsonObject): boolean {
  const pairs = Object.entries(value);
  if (!pairs.length || !pairs.every(([k, v]) => isLanguageCode(k) && (v === null || typeof v === 'string'))) return false;
  // {"id": "..."} alone is an identifier, not an Indonesian text
  return KIND_NAMES.has(key) || !Object.hasOwn(value, 'id');
}

/** A text stored as {"de": "...", "en": "..."}. */
class MapEntry implements Entry {
  readonly kind: string;
  readonly grid: string;
  private readonly data: JsonObject;

  constructor(data: JsonObject, kind: string, grid: string) {
    this.data = data;
    this.kind = kind;
    this.grid = grid;
  }

  private key(lang: string): string {
    return Object.keys(this.data).find((k) => normalize(k) === lang) ?? lang;
  }

  languages(): string[] {
    return Object.entries(this.data).filter(([, v]) => hasText(v)).map(([k]) => normalize(k));
  }

  get(lang: string): string {
    const key = this.key(lang);
    return Object.hasOwn(this.data, key) ? ((this.data[key] as string | null) ?? '') : '';
  }

  set(lang: string, text: string): void {
    this.data[this.key(lang)] = text;
  }

  remove(lang: string): void {
    delete this.data[this.key(lang)];
  }
}

/** The word forms of a grid element. The first form of each language is used for translating. */
class WordFormsEntry implements Entry {
  readonly kind = 'Word form';
  readonly grid: string;
  private readonly forms: Json[];

  constructor(forms: Json[], grid: string) {
    this.forms = forms;
    this.grid = grid;
  }

  private first(lang: string): JsonObject | undefined {
    return this.forms.filter(isObject).find((f) => normalize(f.lang) === lang);
  }

  languages(): string[] {
    const withText = this.forms.filter(isObject).filter((f) => f.lang && hasText(f.value));
    return [...new Set(withText.map((f) => normalize(f.lang)))];
  }

  get(lang: string): string {
    const value = this.first(lang)?.value;
    return typeof value === 'string' ? value : '';
  }

  set(lang: string, text: string): void {
    let form = this.first(lang);
    if (!form) {
      if (!text) return;
      form = structuredClone(this.forms.filter(isObject).find((f) => f.lang) ?? {});
      form.lang = lang;
      if (form.pronunciation) form.pronunciation = ''; // belongs to the other language
      this.forms.push(form);
    }
    form.value = text;
  }

  remove(lang: string): void {
    // word forms without a language are valid for all languages and are kept
    const kept = this.forms.filter((f) => !(isObject(f) && normalize(f.lang) === lang));
    this.forms.splice(0, this.forms.length, ...kept);
  }
}

export class GridFile {
  entries: Entry[] = [];
  readonly gridCount: number;
  private readonly data: JsonObject;
  private readonly indented: boolean;

  /** @param text content of a .grd file. Throws an Error with a readable message if it is something else. */
  constructor(text: string) {
    text = text.replace(/^\uFEFF/, '');
    let data: Json;
    try {
      data = JSON.parse(text);
    } catch {
      throw new Error('This file is damaged or not an AsTeRICS Grid backup file.');
    }
    if (!isObject(data) || !Array.isArray(data.grids)) {
      throw new Error('This is not an AsTeRICS Grid backup file: it contains no grids.');
    }
    this.data = data;
    this.indented = text.slice(0, 200).includes('\n');
    this.gridCount = data.grids.length;
    data.grids.forEach((grid, i) => this.collect(grid, this.gridName(grid, i + 1), ''));
    for (const [key, value] of Object.entries(data)) {
      if (key !== 'grids') this.collect(value, '(general)', key);
    }
  }

  private gridName(grid: Json, number: number): string {
    const label = isObject(grid) ? grid.label : null;
    if (isObject(label)) {
      const name = label[this.contentLanguage()] || Object.values(label).find(Boolean);
      if (typeof name === 'string') return name;
    }
    return `Grid ${number}`;
  }

  private collect(value: Json, grid: string, key: string): void {
    if (Array.isArray(value)) {
      for (const item of value) this.collect(item, grid, key);
    } else if (isObject(value)) {
      if (isTranslationMap(key, value)) {
        if (Object.values(value).some(hasText)) this.entries.push(new MapEntry(value, KIND_NAMES.get(key) ?? key, grid));
        return;
      }
      for (const [k, v] of Object.entries(value)) {
        if (k === 'wordForms' && Array.isArray(v)) {
          const entry = new WordFormsEntry(v, grid);
          if (entry.languages().length) this.entries.push(entry);
        } else {
          this.collect(v, grid, k);
        }
      }
    }
  }

  /** The language that was active when the backup was made. */
  contentLanguage(): string {
    const config = isObject(this.data.metadata) ? this.data.metadata.localeConfig : null;
    return isObject(config) ? normalize(config.contentLang) : '';
  }

  /** Number of texts per language, most complete language first. */
  coverage(): Map<string, number> {
    const counts = new Map<string, number>();
    for (const entry of this.entries) {
      for (const lang of entry.languages()) counts.set(lang, (counts.get(lang) ?? 0) + 1);
    }
    return new Map([...counts].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)));
  }

  bestSource(): string {
    const counts = this.coverage();
    const content = counts.get(this.contentLanguage()) ?? 0;
    const [first] = counts;
    if (!first) return '';
    return content >= 0.8 * first[1] ? this.contentLanguage() : first[0];
  }

  /** Number of texts that exist only in the given languages. */
  entriesLostByRemoving(langs: Iterable<string>): number {
    const removed = new Set(langs);
    return this.entries.filter((e) => e.languages().length && e.languages().every((l) => removed.has(l))).length;
  }

  removeLanguages(langs: Iterable<string>): void {
    const removed = [...langs];
    for (const entry of this.entries) for (const lang of removed) entry.remove(lang);
    this.entries = this.entries.filter((e) => e.languages().length);
  }

  /** Content of the changed file, in the same style (compact or indented) as the original. */
  serialize(): string {
    return JSON.stringify(this.data, null, this.indented ? 2 : 0);
  }
}

/** The language and text to translate from. Falls back to another language if the preferred one is missing. */
export function chooseSource(entry: Entry, preferred: string): { lang: string; text: string } {
  const text = entry.get(preferred);
  if (text.trim()) return { lang: preferred, text };
  const available = entry.languages();
  const lang = ['en', 'de'].find((l) => available.includes(l)) ?? available[0] ?? '';
  return { lang, text: lang && entry.get(lang) };
}
