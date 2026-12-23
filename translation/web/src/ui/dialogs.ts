/** Questions to the user. */
import type { GridFile } from '../core/gridfile.ts';
import { languageLabel } from '../core/languages.ts';
import { $, h, plural } from './dom.ts';

/** Shows the dialog until a button with a value is clicked. Escape and "Cancel" return "". */
function show(content: HTMLElement[], buttons: HTMLButtonElement[]): Promise<string> {
  const dialog = $<HTMLDialogElement>('dialog');
  dialog.setAttribute('aria-labelledby', 'dialog-title');
  dialog.replaceChildren(h('form', { method: 'dialog' }, ...content, h('div', { className: 'buttons' }, ...buttons)));
  dialog.returnValue = '';
  dialog.showModal();
  return new Promise((resolve) => dialog.addEventListener('close', () => resolve(dialog.returnValue), { once: true }));
}

const title = (text: string) => h('h2', { id: 'dialog-title' }, text);
const cancel = () => h('button', { value: '' }, 'Cancel');

export function ask(heading: string, text: string, choices: [value: string, label: string][]): Promise<string> {
  const buttons = choices.map(([value, label], i) => h('button', { value, className: i ? '' : 'primary' }, label));
  return show([title(heading), h('p', {}, text)], [cancel(), ...buttons.reverse()]);
}

export async function tell(heading: string, text: string): Promise<void> {
  await show([title(heading), h('p', {}, text)], [h('button', { value: 'ok', className: 'primary' }, 'OK')]);
}

/** Returns the languages to remove, none if cancelled. */
export async function askLanguagesToRemove(file: GridFile): Promise<string[]> {
  const boxes = [...file.coverage()].map(([lang, count]) => ({
    box: h('input', { type: 'checkbox', value: lang }), text: `${languageLabel(lang)} – ${plural(count, 'text')}`,
  }));
  const info = h('p');
  info.setAttribute('role', 'status');
  const ok = h('button', { value: 'ok', className: 'primary' });
  const removed = () => boxes.filter(({ box }) => box.checked).map(({ box }) => box.value);
  const update = () => {
    const langs = removed();
    const lost = file.entriesLostByRemoving(langs);
    const all = langs.length === boxes.length;
    ok.disabled = !langs.length || all;
    ok.textContent = langs.length ? `Remove ${plural(langs.length, 'language')}` : 'Remove languages';
    info.className = !langs.length ? 'muted' : all || lost ? 'bad' : 'good';
    info.textContent = !langs.length ? 'Tick the languages you want to remove.'
      : all ? 'At least one language must stay. Untick a language to keep it.'
      : lost ? `Warning: ${plural(lost, 'text')} exist only in the languages you are removing and would be lost completely. Translate them first to keep them.`
      : 'No text is lost: every text also exists in a language that stays.';
  };
  const setAll = (on: boolean) => () => {
    for (const { box } of boxes) box.checked = on;
    update();
  };
  const list = h('ul', { className: 'choices', onchange: update },
    ...boxes.map(({ box, text }) => h('li', {}, h('label', { className: 'check' }, box, text))));
  update();
  const answer = await show([
    title('Which languages should be removed from the file?'),
    h('p', { className: 'muted' }, 'All texts in the ticked languages are removed, the other languages stay. Your original file is not changed.'),
    h('div', { className: 'row' }, 'Languages in the file', h('span', { className: 'links' },
      h('button', { type: 'button', className: 'link', onclick: setAll(true) }, 'all'), ' / ',
      h('button', { type: 'button', className: 'link', onclick: setAll(false) }, 'none'))),
    list, info,
  ], [cancel(), ok]);
  return answer ? removed() : [];
}
