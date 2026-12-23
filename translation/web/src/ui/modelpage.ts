/** The page with the language models: what can be downloaded, what is stored. */
import { languageLabel, languageName } from '../core/languages.ts';
import { type Catalogue, downloadSize, modelId } from '../core/models.ts';
import type { ModelInfo } from '../core/types.ts';
import type { InstalledModel } from '../engine/store.ts';
import { $, h, megabytes } from './dom.ts';

export interface ModelActions {
  install(models: ModelInfo[]): void;
  remove(id: string): void;
}

export function showModels(catalogue: Catalogue, installed: Map<string, InstalledModel>, busy: boolean, problem: string, actions: ModelActions): void {
  const stored = [...installed.values()].reduce((sum, m) => sum + m.size, 0);
  const languages = [...new Set([...catalogue.languages('source'), ...catalogue.languages('target')])].filter((l) => l !== 'en')
    .sort((a, b) => languageName(a).localeCompare(languageName(b)));
  $('storage').textContent = problem || (!languages.length ? 'No models are available. Please check the internet connection.'
    : stored ? `Stored in this browser: ${megabytes(stored)}` : 'No models are stored in this browser yet.');

  const direction = (text: string, lang: string, id: string) => {
    const model = catalogue.find(id);
    if (!model) return h('div', {}, h('span', {}, text), h('span', { className: 'muted' }, 'not available'));
    const present = installed.get(id);
    const button = (label: string, onclick: () => void) => {
      const element = h('button', { disabled: busy, onclick }, label);
      element.setAttribute('aria-label', `${label}: ${text} ${languageName(lang)}`);
      return element;
    };
    const buttons = [];
    if (!present) buttons.push(button(`Download (${megabytes(downloadSize(model))})`, () => actions.install([model])));
    else {
      if (present.info.version !== model.version) buttons.push(button(`Update (${megabytes(downloadSize(model))})`, () => actions.install([model])));
      buttons.push(button('Remove', () => actions.remove(id)));
    }
    return h('div', {}, h('span', { className: present ? 'good' : '' }, `${present ? '✓ ' : ''}${text}`), ...buttons);
  };
  $('model-list').replaceChildren(...languages.map((lang) => h('li', {}, h('h3', {}, languageLabel(lang)),
    direction('from', lang, modelId(lang, 'en')), direction('into', lang, modelId('en', lang)))));
}
