/**
 * Compares with the Python code of the desktop app: both must read, check and save files in the same way.
 * More files can be compared with the environment variable GRD_FILES (separated by ";").
 */
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { findSuspicious, isLetter, splitLetter } from '../src/core/checks.ts';
import { LANGUAGE_NAMES } from '../src/core/data.ts';
import { chooseSource, GridFile } from '../src/core/gridfile.ts';
import { canonical, isLanguageCode, languageLabel } from '../src/core/languages.ts';
import { isShortLabel, isUnusable, lowercaseLabel, matchFormat } from '../src/core/rules.ts';
import { SAMPLE } from './sample.ts';

const python = ['python3', 'python'].find((p) => spawnSync(p, ['-c', 'import sys; sys.exit(sys.version_info < (3, 10))']).status === 0);

test('same results as the desktop app', { skip: !python && 'Python 3.10 or newer not found' }, () => {
  const folder = mkdtempSync(join(tmpdir(), 'parity-'));
  try {
    const tricky = {
      ...SAMPLE,
      dictionaries: [{ data: '{"a":1}', name: 'x', x: { de_AT: 'Jause', 'pt-BR': 'pão', zh: '', en: null }, n: [1.5, 1e21, -0.001, 12345678901] }],
      other: { id: 'keep', emoji: '👋🏽 \u2028 \u007f \t"', empty: {}, list: [], text: { de: 'Straße', en: 'STRASSE' } },
    };
    const files = (process.env.GRD_FILES ?? '').split(';').filter(Boolean);
    for (const [name, text] of [['a', JSON.stringify(tricky)], ['b', JSON.stringify(tricky, null, 2)]] as const) {
      writeFileSync(join(folder, name), text);
      files.push(join(folder, name));
    }
    const texts = ['Igel', 'Fir tree', 'TV', 'iPad', "Don't", 'Ich habe Hunger', 'Ich habe großen Hunger', 'A', 'A (Deutsch)', 'Fir-Tree',
      'May', "I'm", '31', 'Bild 6', 'Hallo!', 'Äpfel', 'ÄRGER', ' spielen ', 'a_b', 'x\ny', '', '...', 'İstanbul', 'Собака', '犬', 'Straße', '3D Bild', 'I', 'ä', 'Aa', 'Z/z', 'AA', 'я', 'Ж', 'א', 'D(Englisch) ',
      '犬 (Hund)', 'Arbeitsblatt Z/z', 'you and I', 'Plan B', 'Bild 6 B', 'x B', 'a (b) (c)', 'A ( )', 'Haus\nTür C', 'Vitamin b', 'bla bla'];
    const pairs = texts.flatMap((s) => ['Play.', 'play', 'I', 'HELLO', '', ' "Hi", ', 'Well...', '¿Qué?', 'story 12;', 'ßa', '犬。', 'Unit-Format', '1.', 'x x', 'x x:'].map((r) => [s, r] as const));
    const codes = [...Object.keys(LANGUAGE_NAMES), 'de_AT', 'nb', 'zh-CN', 'zh-Hant', 'en-GB', 'url', 'id', 'constructor', 'iw', '', 'x'];

    const run = spawnSync(python!, [join(import.meta.dirname, 'parity.py')], {
      input: JSON.stringify({ files, pairs, texts, codes }), encoding: 'utf-8', maxBuffer: 2 ** 28, env: { ...process.env, PYTHONUTF8: '1', PYTHONDONTWRITEBYTECODE: '1' },
    });
    assert.equal(run.status, 0, run.stderr);
    const expected = JSON.parse(run.stdout);

    files.forEach((path, n) => {
      const want = expected.files[n];
      const file = new GridFile(readFileSync(path, 'utf-8'));
      const source = file.bestSource();
      const checks = (lang: string) => [...findSuspicious(file.entries, source, lang)].sort((a, b) => a[0] - b[0]);
      assert.deepEqual([...file.coverage()], want.coverage);
      assert.deepEqual([source, file.entries.length, file.gridCount], [want.source, want.count, want.grids]);
      assert.deepEqual(file.entries.map((e) => [e.kind, e.grid, ...Object.values(chooseSource(e, source))]), want.texts);
      assert.deepEqual(Object.fromEntries([...file.coverage().keys()].map((l) => [l, checks(l)])), want.checks);
      file.entries.forEach((e, i) => e.set('fr', `é ${i % 50} “x” / \\`));
      assert.deepEqual(checks('fr'), want.checksNew);
      assert.equal(file.entriesLostByRemoving(['en', 'sq']), want.lost);
      file.removeLanguages(['en']);
      const saved = file.serialize();
      const at = [...saved].findIndex((c, i) => c !== want.saved[i]);
      assert.ok(saved === want.saved, `${path} differs at ${at}: ${saved.slice(at - 40, at + 40)} <> ${want.saved.slice(at - 40, at + 40)}`);
    });
    assert.deepEqual(LANGUAGE_NAMES, expected.names);
    const label = (i: number) => JSON.stringify(pairs[i]);
    pairs.forEach(([s, r], i) => {
      assert.equal(matchFormat(s, r), expected.format[i], label(i));
      assert.equal(isUnusable(s, r), expected.unusable[i], label(i));
    });
    texts.forEach((t, i) => {
      assert.equal(isShortLabel(t), expected.short[i], t);
      assert.equal(lowercaseLabel(t), expected.lower[i], t);
    });
    assert.deepEqual(texts.flatMap((t) => ['de', 'en'].map((l) => [isLetter(t, l), Object.values(splitLetter(t, l) ?? {})])), expected.letters);
    assert.deepEqual(codes.map((c) => [canonical(c), isLanguageCode(c), languageLabel(c)]), expected.codes);
  } finally {
    rmSync(folder, { recursive: true });
  }
});
