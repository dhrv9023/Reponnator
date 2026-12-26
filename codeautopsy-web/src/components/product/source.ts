/** product/source.ts — ask for lines of a file to be shown. Any screen may call it; App mounts the one SourcePanel that answers. */
export const OPEN_SOURCE = 'codeautopsy:open-source';
export interface SourceRef { path: string; start?: number | null; end?: number | null; /** what the reader followed, e.g. a function name */ label?: string | null }
export const openSource = (ref: SourceRef) => window.dispatchEvent(new CustomEvent<SourceRef>(OPEN_SOURCE, { detail: ref }));

/** "app/main.py:3-9" */
export const place = ({ path, start, end }: SourceRef) => `${path}${start ? `:${start}${end && end !== start ? `-${end}` : ''}` : ''}`;
