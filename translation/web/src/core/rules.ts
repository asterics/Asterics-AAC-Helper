/**
 * Rules for translating the short labels of a grid, and checks of the results.
 * Port of gridtranslate/providers.py and find_suspicious in gridfile.py.
 */
import { canonical } from './languages.ts';
import type { Entry } from './gridfile.ts';

const LETTER = /\p{L}/u;

/** Names that are translated worse in lowercase or become ambiguous (march, may) */
const KEEP_CASE = new Set(
  ("I I'm I'll I'd I've Monday Tuesday Wednesday Thursday Friday Saturday Sunday January February March April " +
    'May June July August September October November December Christmas Easter Thanksgiving Halloween').split(' '),
);

const words = (text: string) => text.split(/\s+/).filter(Boolean);
const isUpper = (char: string) => char !== char.toLowerCase();
const isLower = (char: string) => char !== char.toUpperCase();
/** For comparing: like toLowerCase, but also "ß" = "ss" */
const fold = (text: string) => text.toLowerCase().replaceAll('ß', 'ss');

export function isShortLabel(text: string): boolean {
  const count = words(text).length;
  return count > 0 && count <= 3 && !/[.!?:;\n_]/.test(text) && LETTER.test(text);
}

/** "Tree" and "Fir-Tree", but not "TV" or "iPad" */
function isTitle(word: string): boolean {
  const parts = word.match(/\p{L}+/gu) ?? [];
  return parts.length > 0 && isUpper(word.match(LETTER)![0]) && parts.every((p) => /^\p{Lu}[^\p{Lu}]*$/u.test(p));
}

/** Lowercases capitalised words ("Fir tree" -> "fir tree") but keeps acronyms, "I", months and weekdays. */
export function lowercaseLabel(text: string): string {
  return words(text).map((w) => (KEEP_CASE.has(w) || !isTitle(w) ? w : w.toLowerCase())).join(' ');
}

/** Known model garbage and lost numbers ("Story 12" -> "Story"). */
export function isUnusable(source: string, result: string): boolean {
  return !result.trim() || result.toLowerCase().includes('unit-format') || (/\d/.test(source) && !/\d/.test(result));
}

/** Gives the translation the same outer spaces, first letter case and final punctuation as the source. */
export function matchFormat(source: string, result: string): string {
  const core = source.trim();
  result = result.trim();
  if (!core || !result) return result;
  if (!'.,;:!?…'.includes(core.at(-1)!) && '.,;'.includes(result.at(-1)!) && !result.endsWith('..')) {
    result = result.slice(0, -1).trimEnd();
  }
  const first = core.match(LETTER)?.[0] ?? '';
  const index = result.search(LETTER);
  if (first && isUpper(first) && index >= 0) {
    result = result.slice(0, index) + result[index]!.toUpperCase() + result.slice(index + 1);
  } else if (first && isLower(first) && words(core).length <= 3 && result && isUpper(result[0]!)
    && !(isUpper(result) && result === result.toUpperCase()) && !KEEP_CASE.has(words(result)[0]!)) {
    result = result[0]!.toLowerCase() + result.slice(1);
  }
  const start = source.slice(0, source.length - source.trimStart().length);
  const end = source.slice(source.trimEnd().length);
  return start + result + end;
}

export interface Translation {
  text: string;
  /** Empty, or why a person should check this translation */
  doubt: string;
}

/** Translates one text without any rules. "short" asks for a more thorough search. */
export type RawTranslate = (text: string, source: string, target: string, short: boolean) => Promise<string>;

/**
 * Applies the label rules to a translation engine that works via English. Such models often fail on capitalised
 * single words, so short labels are sent in lowercase to the step from English to the target language, and with
 * the original capitalisation if the result is unusable.
 */
export class Translator {
  private readonly cache = new Map<string, Translation>();
  private readonly raw: RawTranslate;

  constructor(raw: RawTranslate) {
    this.raw = raw;
  }

  async translate(text: string, source: string, target: string): Promise<Translation> {
    if (!LETTER.test(text)) return { text, doubt: '' }; // numbers and symbols
    source = canonical(source);
    target = canonical(target);
    if (source === target) return { text, doubt: '' }; // e.g. German -> German (Austria)
    const key = JSON.stringify([text, source, target]);
    let result = this.cache.get(key);
    if (!result) {
      const found = await this.apply(text, source, target);
      result = { text: matchFormat(text, found.text), doubt: found.doubt };
      this.cache.set(key, result);
    }
    return result;
  }

  private async apply(text: string, source: string, target: string): Promise<Translation> {
    const short = isShortLabel(text);
    if (target === 'en' || !short) {
      const result = await this.raw(text, source, target, short);
      if (isUnusable(text, result)) throw new Error('The service found no usable translation.');
      return { text: result, doubt: '' };
    }
    const english = source === 'en' ? text : (await this.translate(text, source, 'en')).text.trim();
    let usable: string | undefined;
    for (const candidate of new Set([lowercaseLabel(english), english])) {
      const result = await this.raw(candidate, 'en', target, short);
      if (isUnusable(text, result)) continue;
      usable = result;
      if (fold(result.replace(/^[ .]+|[ .]+$/g, '')) !== fold(candidate)) return { text: result, doubt: '' };
    }
    if (usable === undefined) throw new Error('The service found no usable translation.');
    return { text: usable, doubt: source === 'en' ? '' : 'Possibly still English' };
  }
}

/** Finds translations that should be checked by a person. Returns entry index -> reason. */
export function findSuspicious(entries: Entry[], source: string, target: string): Map<number, string> {
  const reasons = new Map<number, string>();
  if (source === target) return reasons;
  const sourcesByText = new Map<string, Map<string, number[]>>();
  entries.forEach((entry, i) => {
    const from = fold(entry.get(source).trim());
    const to = fold(entry.get(target).trim());
    if (!from || !to || !LETTER.test(to)) return;
    if (from === to) reasons.set(i, 'Same text as in the source language');
    const bySource = sourcesByText.get(to) ?? new Map<string, number[]>();
    sourcesByText.set(to, bySource.set(from, [...(bySource.get(from) ?? []), i]));
  });
  for (const bySource of sourcesByText.values()) {
    if (bySource.size < 2) continue;
    for (const i of [...bySource.values()].flat()) {
      if (!reasons.has(i)) reasons.set(i, `Same translation for ${bySource.size} different source texts`);
    }
  }
  return reasons;
}
