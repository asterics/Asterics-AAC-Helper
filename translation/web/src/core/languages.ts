/** Language codes and names. Port of gridtranslate/languages.py. */
import { ALIASES, LANGUAGE_NAMES } from './data.ts';

const names = new Map(Object.entries(LANGUAGE_NAMES));
const aliases = new Map(Object.entries(ALIASES));
const CODE_PATTERN = /^[a-z]{2,3}(-[a-z0-9]{2,8})*$/;

/** "de_AT" -> "de-at" */
export function normalize(code: unknown): string {
  return typeof code === 'string' ? code.trim().replaceAll('_', '-').toLowerCase() : '';
}

/** Reduces a code to a known one, e.g. "de-at" -> "de", "nb" -> "no". */
export function canonical(code: unknown): string {
  let norm = normalize(code);
  norm = aliases.get(norm) ?? norm;
  if (names.has(norm)) return norm;
  const base = norm.split('-')[0]!;
  return aliases.get(base) ?? base;
}

export function isLanguageCode(key: string): boolean {
  return CODE_PATTERN.test(normalize(key)) && names.has(canonical(key));
}

export function languageName(code: string): string {
  const norm = normalize(code);
  const name = names.get(aliases.get(norm) ?? norm);
  if (name) return name;
  const base = names.get(canonical(code));
  const dash = norm.indexOf('-');
  return base && dash >= 0 ? `${base} (${norm.slice(dash + 1).toUpperCase()})` : base || code;
}

/** Name with code, e.g. "Albanian (sq)" or "Chinese (Simplified, zh)". */
export function languageLabel(code: string): string {
  const name = languageName(code);
  if (name === code) return code;
  return name.endsWith(')') ? `${name.slice(0, -1)}, ${code})` : `${name} (${code})`;
}

const ownNames = new Map<string, Map<string, string>>();

/** "Deutsch" -> "German" if the text is the name of a language, otherwise undefined. Uses the names the browser knows. */
export function englishLanguageName(text: string, lang: string): string | undefined {
  let own = ownNames.get(lang);
  if (!own) {
    own = new Map();
    const display = new Intl.DisplayNames([lang], { type: 'language', fallback: 'none' });
    // browsers without this language answer in another one
    if (display.resolvedOptions().locale.split('-')[0] === lang.split('-')[0]) {
      for (const [code, name] of names) {
        const translated = name.includes('(') ? undefined : display.of(code);
        if (translated) own.set(translated.toLowerCase(), name);
      }
    }
    ownNames.set(lang, own);
  }
  return own.get(text.trim().toLowerCase());
}
