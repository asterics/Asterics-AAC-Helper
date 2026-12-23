/** Small helpers for the page. */

/** The element with this id, which must exist in index.html. */
export function $<T extends HTMLElement = HTMLElement>(id: string): T {
  const element = document.getElementById(id);
  if (!element) throw new Error(`Missing element: ${id}`);
  return element as T;
}

/** Creates an element. Texts are never interpreted as HTML. */
export function h<K extends keyof HTMLElementTagNameMap>(
  tag: K, props: Partial<HTMLElementTagNameMap[K]> = {}, ...children: (Node | string)[]
): HTMLElementTagNameMap[K] {
  const element = Object.assign(document.createElement(tag), props);
  element.append(...children);
  return element;
}

/** Fills a select box, but only if something changed: rebuilding would close an open list. */
export function fillSelect(select: HTMLSelectElement, options: [value: string, text: string][], value: string): void {
  const key = JSON.stringify(options);
  if (select.dataset.options !== key) {
    select.dataset.options = key;
    select.replaceChildren(...options.map(([v, text]) => new Option(text, v)));
  }
  select.value = value;
}

export const megabytes = (bytes: number) => `${Math.max(1, Math.round(bytes / 1e6))} MB`;
export const plural = (count: number, word: string) => `${count} ${word}${count === 1 ? '' : 's'}`;

let pointerDown = false;
addEventListener('pointerdown', () => (pointerDown = true), true);
for (const type of ['pointerup', 'pointercancel']) addEventListener(type, () => (pointerDown = false), true);

/** Runs the task after a click that is just happening. If the page moved before, the click would miss its button. */
export function afterClick(task: () => void): void {
  if (!pointerDown) task();
  else addEventListener('pointerup', () => setTimeout(task), { once: true });
}
