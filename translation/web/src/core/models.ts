/** Which models exist and which are needed for a translation. */
import { canonical, languageName } from './languages.ts';
import type { ModelInfo } from './types.ts';

export const modelId = (source: string, target: string) => `${source}-${target}`;

export const downloadSize = (model: ModelInfo) => Object.values(model.files).reduce((sum, f) => sum + f.size, 0);

export class Catalogue {
  private readonly models: Map<string, ModelInfo>;

  constructor(models: ModelInfo[]) {
    this.models = new Map(models.map((m) => [modelId(m.source, m.target), m]));
  }

  find(id: string): ModelInfo | undefined {
    return this.models.get(id);
  }

  /** Languages that can be translated from ("source") or into ("target"). */
  languages(side: 'source' | 'target'): string[] {
    return [...new Set(['en', ...[...this.models.values()].map((m) => m[side])])].sort();
  }

  supports(source: string, target: string): boolean {
    try {
      this.needed(source, target);
      return true;
    } catch {
      return false;
    }
  }

  /** The models for a translation: none for the same language, one from or into English, otherwise two. */
  needed(source: string, target: string): string[] {
    source = canonical(source);
    target = canonical(target);
    if (source === target) return [];
    const steps = source === 'en' || target === 'en' ? [[source, target]] : [[source, 'en'], ['en', target]];
    return steps.map(([from, to]) => {
      const id = modelId(from!, to!);
      if (!this.models.has(id)) throw new Error(`There is no offline model for ${languageName(from!)} → ${languageName(to!)}.`);
      return id;
    });
  }
}
