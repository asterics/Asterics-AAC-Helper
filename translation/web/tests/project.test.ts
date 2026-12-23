import assert from 'node:assert/strict';
import { test } from 'node:test';
import { GridFile } from '../src/core/gridfile.ts';
import { Project } from '../src/core/project.ts';
import { SAMPLE } from './sample.ts';

const open = (supported = (_: string, target: string) => target !== 'fr') =>
  new Project(new GridFile(JSON.stringify(SAMPLE)), 'school.grd', supported);

test('ticks incomplete languages that can be translated', () => {
  const project = open();
  assert.equal(project.source, 'de');
  assert.deepEqual(project.selectedTargets, ['en']);
  assert.deepEqual(open(() => false).selectedTargets, []);
  project.setSource('en');
  assert.deepEqual([...project.targets], [['de', false]]);
});

test('translates only missing texts, or all with "replace"', () => {
  const project = open();
  assert.deepEqual(project.jobs().map((j) => j.text), ['Apfel', 'Äpfel', 'Hallo']);
  assert.equal(project.jobs(['en'], true).length, 5); // not the text that exists only in English
  const fallback = project.jobs(['sq']).find((j) => j.text === 'Only English')!;
  assert.equal(fallback.source, 'en');
});

test('status after translating, failing and editing', () => {
  const project = open();
  const [apple, apples, hello] = project.jobs();
  const state = (job: typeof apple) => project.status(job!.entry, 'en');
  assert.equal(state(apple).state, 'missing');
  project.setTranslated(apple!, { text: 'Apple', doubt: '' });
  project.setTranslated(apples!, { text: 'Äppel', doubt: 'Possibly still English' });
  project.setFailed(hello!, 'No result');
  project.updateChecks('en');
  assert.deepEqual(state(apple), { state: 'new', label: 'Translated', reason: '' });
  assert.deepEqual(state(apples), { state: 'check', label: 'Please check', reason: 'Possibly still English' });
  assert.ok(project.matches(apples!.entry, 'en', 'new'));
  assert.deepEqual(state(hello), { state: 'failed', label: 'Failed', reason: 'No result' });
  assert.equal(project.edit(apples!.entry, 'en', 'Äppel'), false);
  assert.ok(project.edit(apples!.entry, 'en', 'Apples'));
  assert.equal(state(apples).label, 'Edited');
  project.setFailed(apple!, 'No result'); // keeps the old text
  assert.equal(apple!.entry.get('en'), 'Apple');
  assert.ok(project.edit(apple!.entry, 'en', ''));
  assert.equal(state(apple).state, 'missing');
});

test('removing languages keeps the marks of the others', () => {
  const project = open();
  const job = project.jobs()[0]!;
  project.setTranslated(job, { text: 'Apple', doubt: '' });
  project.targets.set('sq', true);
  project.removeLanguages(['de']);
  assert.equal(project.source, 'en');
  assert.deepEqual([...project.targets], [['sq', true]]);
  assert.equal(project.status(job.entry, 'en').label, 'Translated');
  assert.ok(project.unsaved);
});

test('work can be continued later', () => {
  const project = open();
  const [apple, apples, hello] = project.jobs();
  project.edit(project.file.entries[0]!, 'en', 'Start page');
  // this entry has no text any more and is not found again, which must not mix up the others
  project.file.entries[1]!.set('de', '');
  project.edit(project.file.entries[1]!, 'en', '');
  project.setTranslated(apple!, { text: 'Apple', doubt: 'Possibly still English', english: 'Apple' });
  project.setFailed(hello!, 'No result');
  project.edit(apples!.entry, 'en', 'Apples');
  project.targets.set('sq', true);
  const again = Project.restore(structuredClone(project.snapshot()));
  assert.equal(again.file.entries.length, project.file.entries.length - 1);
  const states = (p: Project) => p.file.entries.filter((e) => e.languages().length).map((e) => [e.get('de'), e.get('en'), p.status(e, 'en')]);
  assert.deepEqual(states(again), states(project));
  assert.deepEqual([again.source, again.name, [...again.targets], again.unsaved], ['de', 'school.grd', [['en', true], ['sq', true]], true]);
  assert.equal(again.file.serialize(), project.file.serialize());
});

test('name of the saved file', () => {
  const project = open();
  assert.equal(project.saveName, 'school.translated.grd');
  project.name = 'school.translated.grd';
  assert.equal(project.saveName, 'school.translated.grd');
});
