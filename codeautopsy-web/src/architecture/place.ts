import type { Link } from '../api/client';

/** A place as text: `file:12-20`, `file:12`, or the file alone. */
export const placeOf = (s: Link) => (s.start_line ? `${s.file}:${s.start_line}${s.end_line && s.end_line !== s.start_line ? `-${s.end_line}` : ''}` : s.file);
