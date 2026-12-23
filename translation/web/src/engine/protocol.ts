/** Messages between client.ts and worker.ts. */
import type { ModelInfo } from '../core/types.ts';

export type Call =
  | { action: 'list' }
  | { action: 'install'; model: ModelInfo; server: string }
  | { action: 'remove'; id: string }
  | { action: 'translate'; text: string; source: string; target: string; short: boolean };

export type Reply =
  | { number: number; progress: number }
  | { number: number; result: unknown }
  | { number: number; error: string; aborted: boolean };
