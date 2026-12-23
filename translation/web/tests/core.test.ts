import assert from 'node:assert/strict';
import { test } from 'node:test';
import { chooseSource, GridFile } from '../src/core/gridfile.ts';
import { canonical, isLanguageCode, languageLabel } from '../src/core/languages.ts';
import { Catalogue } from '../src/core/models.ts';
import { findSuspicious, matchFormat, Translator } from '../src/core/rules.ts';
import { SAMPLE } from './sample.ts';

const open = () => new GridFile(JSON.stringify(SAMPLE));

test('finds texts', () => {
  const file = open();
  assert.equal(file.entries.length, 6);
  assert.deepEqual([...file.coverage()], [['de', 5], ['en', 3]]);
  assert.equal(file.bestSource(), 'de');
});

test('falls back to another source language', () => {
  const entry = open().entries.find((e) => e.get('en') === 'Only English')!;
  assert.deepEqual(chooseSource(entry, 'de'), { lang: 'en', text: 'Only English' });
});

test('adds word forms for a new language', () => {
  const file = open();
  file.entries.find((e) => e.kind === 'Word form')!.set('sq', 'Mollë');
  const forms = JSON.parse(file.serialize()).grids[0].gridElements[1].wordForms;
  assert.deepEqual(forms.at(-1), { lang: 'sq', tags: ['PLURAL'], value: 'Mollë', pronunciation: '' });
  assert.deepEqual(forms[1], { value: 'neutral' });
});

test('saves unchanged files unchanged, compact and indented', () => {
  for (const indent of [0, 2]) {
    const text = JSON.stringify(SAMPLE, null, indent);
    assert.equal(new GridFile('\uFEFF' + text).serialize(), text);
  }
});

test('removes languages', () => {
  const file = open();
  assert.equal(file.entriesLostByRemoving(['en']), 1);
  file.removeLanguages(['en']);
  assert.deepEqual([...file.coverage()], [['de', 5]]);
});

test('rejects other files', () => {
  assert.throws(() => new GridFile('{"a": 1}'), /no grids/);
  assert.throws(() => new GridFile('PK...'), /damaged/);
});

test('finds suspicious translations', () => {
  const { entries } = open();
  for (const e of entries) if (['Igel', 'Apfel', 'Start'].includes(e.get('de'))) e.set('sq', 'x');
  assert.equal(findSuspicious(entries, 'de', 'sq').size, 3);
});

test('label rules', async () => {
  const answers: Record<string, string> = {
    'Igel>en': 'Hedgehog', 'Hedgehog>sq': 'Hedgehog', 'hedgehog>sq': 'iriq',
    'Pulli>en': 'Pulli', 'Pulli>sq': 'unit-format', 'pulli>sq': 'Unit-format',
    'Bild 6>en': 'Picture 6', 'picture 6>sq': 'Figura', 'Picture 6>sq': 'Figura 6',
    'Spatz>en': 'Sparrow', 'sparrow>sq': 'sparrow', 'Sparrow>sq': 'Sparrow',
    'Wie geht es dir?>sq': 'Si jeni?',
  };
  const asked: string[] = [];
  const translator = new Translator(async (text, _source, target, short) => {
    asked.push(`${text}>${target}${short ? ' short' : ''}`);
    return answers[`${text}>${target}`]!;
  });
  const get = (text: string) => translator.translate(text, 'de', 'sq');
  assert.deepEqual(await get('Igel'), { text: 'Iriq', doubt: '' });
  assert.deepEqual(asked, ['Igel>en short', 'hedgehog>sq short']);
  await get('Igel');
  assert.equal(asked.length, 2); // from the cache
  assert.equal((await get('Bild 6')).text, 'Figura 6');
  assert.equal((await get('31')).text, '31');
  assert.deepEqual(await get('Spatz'), { text: 'Sparrow', doubt: 'Possibly still English' });
  assert.equal((await get('Wie geht es dir?')).text, 'Si jeni?');
  assert.equal(asked.at(-1), 'Wie geht es dir?>sq'); // not a short label
  await assert.rejects(get('Pulli'), /no usable translation/);
});

test('format of the source is kept', () => {
  assert.equal(matchFormat('Heute ist ', 'Today,'), 'Today ');
  assert.equal(matchFormat('spielen', 'Play.'), 'play');
  assert.equal(matchFormat('Hallo!', 'hello!'), 'Hello!');
  assert.equal(matchFormat('ich', 'I'), 'I');
});

test('languages and models', () => {
  assert.deepEqual(['de_AT', 'nb', 'zh-CN', 'zh-TW'].map(canonical), ['de', 'no', 'zh', 'zh-tw']);
  assert.ok(!isLanguageCode('url') && !isLanguageCode('constructor'));
  assert.equal(languageLabel('zh'), 'Chinese (Simplified, zh)');
  const models = new Catalogue([['de', 'en'], ['en', 'sq'], ['en', 'zh-tw']].map(([source, target]) => (
    { source: source!, target: target!, version: '1', files: {} })));
  assert.deepEqual(models.needed('de-AT', 'sq'), ['de-en', 'en-sq']);
  assert.deepEqual(models.needed('en', 'zh-TW'), ['en-zh-tw']);
  assert.deepEqual(models.needed('de', 'de-CH'), []);
  assert.throws(() => models.needed('sq', 'de'), /no offline model/);
  assert.deepEqual(models.languages('target'), ['en', 'sq', 'zh-tw']);
});
