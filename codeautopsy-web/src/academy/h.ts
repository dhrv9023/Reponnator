/** Tiny constructors so content files read like prose instead of object soup. */
import type { Block, QA } from './types';

export const h2 = (text: string, id: string): Block => ({ t: 'h2', text, id });
export const h3 = (text: string): Block => ({ t: 'h3', text });
export const p = (text: string): Block => ({ t: 'p', text });
export const ul = (...items: string[]): Block => ({ t: 'ul', items });
export const ol = (...items: string[]): Block => ({ t: 'ol', items });
export const code = (lang: 'python' | 'typescript' | 'json' | 'bash' | 'text', src: string, title?: string): Block => ({
  t: 'code', lang, title, code: src.replace(/^\n/, '').replace(/\s+$/, ''),
});
export const callout = (tone: 'info' | 'warn' | 'danger' | 'success' | 'planned', title: string, text: string): Block => ({
  t: 'callout', tone, title, text,
});
export const table = (head: string[], ...rows: string[][]): Block => ({ t: 'table', head, rows });
export const details = (summary: string, ...blocks: Block[]): Block => ({ t: 'details', summary, blocks });
export const qa = (...items: QA[]): Block => ({ t: 'qa', items });
export const quiz = (...items: { q: string; a: string }[]): Block => ({ t: 'quiz', items });
