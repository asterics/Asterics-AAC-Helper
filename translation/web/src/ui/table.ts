/** The table with all texts: filter, search, sorting, selecting and editing. */
import { chooseSource, type Entry } from '../core/gridfile.ts';
import { languageName } from '../core/languages.ts';
import type { Filter, Project } from '../core/project.ts';
import { $, afterClick, h, plural } from './dom.ts';

/** More rows are added when the user scrolls to the end, because thousands at once are slow on tablets. */
const CHUNK = 100;

type SortKey = 'grid' | 'from' | 'to' | 'status';

interface Row {
  tr: HTMLTableRowElement;
  pick: HTMLInputElement;
  from: HTMLElement;
  to: HTMLTableCellElement;
  button: HTMLButtonElement;
  status: HTMLElement;
  reason: HTMLElement;
}

export class TextTable {
  readonly selected = new Set<Entry>();
  target = '';
  private project: Project | undefined;
  private shown: Entry[] = [];
  private readonly rows = new Map<Entry, Row>();
  private sort: { key: SortKey; down: boolean } | undefined;
  private locked = false;
  private readonly body = $('rows');
  private readonly filter = $<HTMLSelectElement>('filter');
  private readonly search = $<HTMLInputElement>('search');
  private readonly pickAll = $<HTMLInputElement>('pick-all');
  private readonly changed: (edited: boolean) => void;

  /** @param changed called after the selection changed or a text was edited */
  constructor(changed: (edited: boolean) => void) {
    this.changed = changed;
    this.filter.onchange = this.search.oninput = () => this.apply();
    this.pickAll.onchange = () => {
      for (const entry of this.pickAll.checked ? this.shown : [...this.selected]) this.select(entry, this.pickAll.checked);
      this.updateCount();
      this.changed(false);
    };
    for (const button of document.querySelectorAll<HTMLButtonElement>('[data-sort]')) {
      button.onclick = () => this.sortBy(button.dataset.sort as SortKey);
    }
    new IntersectionObserver((seen) => seen.some((s) => s.isIntersecting) && this.addRows()).observe($('more'));
  }

  /** Shows a project or language. Filter and search stay, except for a new file. */
  show(project: Project, target: string): void {
    if (project !== this.project) {
      this.filter.value = 'all';
      this.search.value = '';
      this.sort = undefined;
      this.markSort();
    }
    this.project = project;
    this.target = target;
    $('head-from').textContent = `${languageName(project.source)} (source)`;
    $('head-to').textContent = target ? languageName(target) : 'Translation';
    project.updateChecks(target);
    this.apply();
  }

  /** While translating, texts can't be edited or selected. */
  lock(locked: boolean): void {
    this.locked = locked;
    this.pickAll.disabled = locked;
    for (const row of this.rows.values()) row.button.disabled = row.pick.disabled = locked || !this.target;
  }

  /** Updates the shown rows in place. Rows don't disappear while the user works with them, even if the filter changed. */
  refresh(): void {
    if (!this.project) return;
    this.project.updateChecks(this.target);
    for (const [entry, row] of this.rows) this.fill(entry, row);
    this.updateCount();
  }

  refreshEntry(entry: Entry, lang: string): void {
    const row = this.rows.get(entry);
    if (row && lang === this.target) this.fill(entry, row);
  }

  private apply(): void {
    const { project, target } = this;
    if (!project) return;
    const words = this.search.value.trim().toLowerCase();
    this.shown = project.file.entries.filter((entry) => (!target || project.matches(entry, target, this.filter.value as Filter))
      && (!words || [entry.grid, entry.get(project.source), entry.get(target)].some((text) => text.toLowerCase().includes(words))));
    if (this.sort) {
      const { key, down } = this.sort;
      const value = (e: Entry) => key === 'grid' ? e.grid : key === 'from' ? chooseSource(e, project.source).text
        : key === 'to' ? e.get(target) : project.status(e, target).label;
      const { compare } = new Intl.Collator(key === 'to' && target ? target : undefined, { numeric: true });
      this.shown = this.shown.map((entry) => ({ entry, v: value(entry) }))
        .sort((a, b) => compare(a.v, b.v) * (down ? -1 : 1)).map(({ entry }) => entry);
    }
    const visible = new Set(this.shown);
    for (const entry of this.selected) if (!visible.has(entry)) this.selected.delete(entry);
    this.rows.clear();
    this.body.replaceChildren();
    $('scroll').scrollTop = 0;
    this.addRows();
    $('empty').hidden = this.shown.length > 0;
    $('empty').textContent = 'No texts match the filter.';
    this.updateCount();
    this.changed(false);
  }

  private addRows(): void {
    if (!this.project) return;
    const start = this.rows.size;
    const next = this.shown.slice(start, start + CHUNK);
    this.body.append(...next.map((entry) => {
      const row = this.createRow(entry);
      this.rows.set(entry, row);
      this.fill(entry, row);
      return row.tr;
    }));
    // the end can still be visible on a large screen, then the observer would not report it again
    if (next.length && $('more').getBoundingClientRect().top < innerHeight) requestAnimationFrame(() => this.addRows());
  }

  private createRow(entry: Entry): Row {
    const pick = h('input', { type: 'checkbox', ariaLabel: 'Select' });
    pick.onchange = () => {
      this.select(entry, pick.checked);
      this.updateCount();
      this.changed(false);
    };
    const button = h('button', { className: 'edit', title: 'Click to edit' });
    button.onclick = () => this.edit(entry, row);
    const row: Row = {
      tr: h('tr'), pick, from: h('td', { className: 'from' }), to: h('td', { className: 'to' }, button), button,
      status: h('span'), reason: h('small'),
    };
    row.tr.append(h('td', { className: 'pick' }, pick), h('td', { className: 'grid' }, entry.grid, h('small', {}, entry.kind)),
      row.from, row.to, h('td', { className: 'status' }, row.status, row.reason));
    return row;
  }

  private fill(entry: Entry, row: Row): void {
    const { project, target } = this;
    const { lang, text } = chooseSource(entry, project!.source);
    row.from.replaceChildren(...(lang === project!.source ? [] : [h('small', { className: 'other', title: languageName(lang) }, lang)]),
      h('span', { lang, dir: 'auto' }, text));
    row.button.textContent = entry.get(target) || '–';
    row.button.lang = target;
    row.button.dir = 'auto';
    row.button.setAttribute('aria-label', `${languageName(target)}: ${entry.get(target) || 'missing'}. Edit`);
    row.button.disabled = row.pick.disabled = this.locked || !target;
    const { state, label, reason } = project!.status(entry, target);
    row.status.className = `state ${state}`;
    row.status.textContent = target ? label : '';
    row.reason.textContent = reason;
    row.pick.checked = this.selected.has(entry);
  }

  private select(entry: Entry, on: boolean): void {
    if (on) this.selected.add(entry);
    else this.selected.delete(entry);
    const row = this.rows.get(entry);
    if (row) row.pick.checked = on;
  }

  private updateCount(): void {
    const { size } = this.selected;
    this.pickAll.checked = size > 0 && size === this.shown.length;
    this.pickAll.indeterminate = size > 0 && size < this.shown.length;
    const all = this.project?.file.entries.length ?? 0;
    $('count').textContent = `${this.shown.length} of ${plural(all, 'text')} shown${size ? `, ${size} selected` : ''}`;
  }

  private edit(entry: Entry, row: Row): void {
    const { target } = this;
    const field = h('textarea', { value: entry.get(target), lang: target, dir: 'auto', rows: 1, enterKeyHint: 'done' });
    field.setAttribute('aria-label', `Translation into ${languageName(target)}. Enter saves, Escape cancels.`);
    const fit = () => {
      field.style.height = 'auto';
      field.style.height = `${field.scrollHeight}px`;
    };
    let finished = false;
    const finish = (save: boolean, focus: boolean) => {
      if (finished) return;
      finished = true;
      const edited = save && this.project!.edit(entry, target, field.value);
      afterClick(() => {
        field.replaceWith(row.button);
        if (focus) row.button.focus();
        if (!edited) return;
        this.refresh();
        this.changed(true);
      });
    };
    field.oninput = fit;
    field.onblur = () => finish(true, false);
    field.onkeydown = (event) => {
      if (event.isComposing) return; // Enter belongs to the input method, e.g. for Japanese
      if (event.key === 'Enter' && !event.shiftKey) {
        event.preventDefault();
        finish(true, true);
      } else if (event.key === 'Escape') {
        finish(false, true);
      }
    };
    row.button.replaceWith(field);
    fit();
    field.focus();
    field.select();
  }

  private sortBy(key: SortKey): void {
    // ascending, descending, order of the file
    this.sort = this.sort?.key !== key ? { key, down: false } : this.sort.down ? undefined : { key, down: true };
    this.markSort();
    this.apply();
  }

  private markSort(): void {
    for (const button of document.querySelectorAll<HTMLButtonElement>('[data-sort]')) {
      const active = this.sort?.key === button.dataset.sort;
      button.closest('th')!.ariaSort = active ? (this.sort!.down ? 'descending' : 'ascending') : 'none';
    }
  }
}
