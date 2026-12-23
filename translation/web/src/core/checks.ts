/**
 * Single letters in labels, and checks that find doubtful translations. Port of gridtranslate/checks.py.
 */
import type { Entry } from './gridfile.ts';

const LETTER = /\p{L}/u;
const BRACKETS = /^(\s*([\p{L}\p{N}_])\s*\()([^()]+)(\)\s*)$/u;
const AT_END = /^(\s*)(\S.*?)(\s+([\p{L}\p{N}_](?:\/[\p{L}\p{N}_])?)\s*)$/su;
const SINGLE = /[\p{L}\p{N}_](?:\/[\p{L}\p{N}_])?(?![\p{L}\p{N}_])/gu;

/** For comparing: like toLowerCase, but also "ß" = "ss" */
export const fold = (text: string) => text.toLowerCase().replaceAll('ß', 'ss');
export const words = (text: string) => text.split(/\s+/).filter(Boolean);
export const isUpper = (char: string) => char !== char.toLowerCase();

function script(char: string): string {
  if (!LETTER.test(char)) return '';
  return /\p{Script=Latin}/u.test(char) ? 'Latin' : /\p{Script=Greek}/u.test(char) ? 'Greek'
    : /\p{Script=Cyrillic}/u.test(char) ? 'Cyrillic' : '';
}

/** A letter of the alphabet: "A", "b", also "Aa" or "A/a". Not a word like the English "I" or a Chinese character. */
export function isLetter(text: string, lang: string): boolean {
  const core = [...text.trim().normalize('NFC')];
  if (!core.length || (lang === 'en' && core.join('') === 'I') || core.join('').toLowerCase() === 'я') return false;
  const [first, last] = [core[0]!, core.at(-1)!];
  if (!script(first) || !script(last) || first.toLowerCase() !== last.toLowerCase()) return false;
  return core.length === 1 || (first !== last && core.slice(1, -1).every((c) => ' /,-'.includes(c)));
}

export interface Split {
  before: string;
  words: string;
  after: string;
  letter: string;
}

/** Separates a letter that must stay: "D (Englisch)" -> "D (", "Englisch", ")" and "Plan B" -> "", "Plan", " B". */
export function splitLetter(text: string, lang: string): Split | null {
  let m = BRACKETS.exec(text);
  if (m && isLetter(m[2]!, lang) && m[3]!.trim()) return { before: m[1]!, words: m[3]!, after: m[4]!, letter: m[2]! };
  m = AT_END.exec(text);
  if (m && isUpper([...m[4]!][0]!) && isLetter(m[4]!, lang) && /\p{L}{2}/u.test(m[2]!)) {
    return { before: m[1]!, words: m[2]!, after: m[3]!, letter: m[4]! };
  }
  return null;
}

function repeated(text: string): boolean {
  const all = words(fold(text));
  return all.some((word, i) => i > 0 && word === all[i - 1]);
}

/** A reason why this single translation is doubtful, or an empty text. */
function mistake(src: string, trg: string, source: string, english: string): string {
  const split = splitLetter(src, source);
  if (split && ![...trg.matchAll(SINGLE)].some(([found]) => found === split.letter)) return `The letter ${split.letter} is missing`;
  if (src.includes('(') && !/[(（]/.test(trg)) return 'The part in brackets is missing';
  if (/\p{Nd}/u.test(src) && !/\p{Nd}/u.test(trg)) return 'The number is missing';
  if (repeated(trg) && !repeated(src)) return 'A word is repeated';
  if (':;'.includes(trg.at(-1)!) && !':;'.includes(src.at(-1)!)) return 'Additional punctuation at the end';
  if (fold(src) === fold(trg)) {
    const abbreviation = src === src.toUpperCase() && isUpper(src) && [...src].length <= 4;
    return abbreviation ? '' : 'Same text as in the source language';
  }
  return fold(english) === fold(trg) ? 'Possibly still English' : '';
}

/** What similar words have in common: "Cafe" and "coffee" -> "cf". */
const skeleton = (text: string) =>
  fold(text).normalize('NFD').replace(/\p{Mn}/gu, '').replace(/[aeiouy]/g, '').replace(/(.)\1+/gsu, '$1');

const isSimilar = (a: string, b: string) => Math.min(a.length, b.length) > 1 && (a.startsWith(b) || b.startsWith(a));

/**
 * How many of the texts differ in meaning. Each is a map of language -> text. Texts that are the same or similar in any
 * language count as one: they have the same translation, so they are most likely the same word.
 */
function countMeanings(texts: Map<string, string>[]): number {
  let groups: { keys: Set<string>; bones: [lang: string, bone: string][] }[] = [];
  for (const text of new Map(texts.map((t) => [JSON.stringify([...t].sort()), t])).values()) {
    const keys = new Set([...text].map(([lang, value]) => `${lang} ${fold(value)}`));
    const bones = [...text].map(([lang, value]): [string, string] => [lang, skeleton(value)]);
    const similar = new Set(groups.filter((g) => [...keys].some((key) => g.keys.has(key))
      || bones.some(([lang, a]) => g.bones.some(([other, b]) => lang === other && isSimilar(a, b)))));
    groups = groups.filter((g) => !similar.has(g));
    groups.push({ keys: new Set([keys, ...[...similar].map((g) => g.keys)].flatMap((k) => [...k])),
      bones: [bones, ...[...similar].map((g) => g.bones)].flat() });
  }
  return groups.length;
}

/**
 * Finds translations that should be checked by a person. Returns entry index -> reason.
 * @param english the English text that was used in between, if the file has none
 */
export function findSuspicious(entries: Entry[], source: string, target: string, english = (_: Entry) => ''): Map<number, string> {
  const reasons = new Map<number, string>();
  const same = new Map<string, number[]>();
  if (source === target) return reasons;
  const inEnglish = (entry: Entry) => (target === 'en' ? '' : (entry.get('en') || english(entry)).trim());
  entries.forEach((entry, i) => {
    const src = entry.get(source).trim();
    const trg = entry.get(target).trim();
    if (!src || !trg || !LETTER.test(src)) return;
    if (isLetter(src, source)) {
      // another alphabet can have another letter, e.g. in Greek
      if (fold(src) !== fold(trg) && !([...trg].length === 1 && script(trg) !== script([...src][0]!))) {
        reasons.set(i, 'A single letter should stay the same');
      }
      return;
    }
    if (!LETTER.test(trg)) return;
    const reason = mistake(src, trg, source, inEnglish(entry));
    if (reason) reasons.set(i, reason);
    else same.set(fold(trg), [...(same.get(fold(trg)) ?? []), i]);
  });
  for (const indexes of same.values()) {
    if (new Set(indexes.map((i) => fold(entries[i]!.get(source).trim()))).size < 2) continue;
    const count = countMeanings(indexes.map((i) => {
      const entry = entries[i]!;
      const texts = new Map(entry.languages().filter((l) => l !== target).map((l) => [l, entry.get(l).trim()]));
      if (english(entry)) texts.set('between', english(entry).trim());
      return texts;
    }));
    if (count > 1) for (const i of indexes) reasons.set(i, `Same translation for ${count} different texts`);
  }
  return reasons;
}
