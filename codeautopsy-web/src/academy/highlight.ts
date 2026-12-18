/**
 * academy/highlight.ts — a deliberately small syntax highlighter.
 *
 * No highlighter library is used on purpose: the Academy must work offline and
 * the project avoids new dependencies. It is a regex tokenizer, good enough for
 * the short snippets shown here; it is not a parser.
 */

export type TokenKind = 'comment' | 'string' | 'keyword' | 'number' | 'fn' | 'plain';
export type Token = { kind: TokenKind; text: string };

const KEYWORDS: Record<string, string[]> = {
  python: ['def', 'class', 'return', 'if', 'elif', 'else', 'for', 'in', 'not', 'and', 'or', 'import', 'from', 'as', 'with', 'try',
    'except', 'raise', 'None', 'True', 'False', 'continue', 'break', 'pass', 'lambda', 'yield', 'async', 'await', 'is', 'while', 'assert'],
  typescript: ['const', 'let', 'var', 'function', 'return', 'if', 'else', 'for', 'of', 'in', 'import', 'from', 'export', 'default',
    'type', 'interface', 'extends', 'new', 'null', 'undefined', 'true', 'false', 'as', 'async', 'await', 'switch', 'case'],
  bash: ['cd', 'python', 'pip', 'npm', 'pytest', 'git', 'export', 'echo'],
  json: ['true', 'false', 'null'],
  text: [],
};

export function tokenize(src: string, lang: string): Token[] {
  const kw = new Set(KEYWORDS[lang] ?? []);
  const commentRe = lang === 'bash' || lang === 'python' ? '#[^\\n]*' : lang === 'typescript' ? '//[^\\n]*' : '(?!x)x';
  const re = new RegExp(
    `(${commentRe})|("""[\\s\\S]*?"""|'''[\\s\\S]*?'''|"(?:\\\\.|[^"\\\\\\n])*"|'(?:\\\\.|[^'\\\\\\n])*'|\`(?:\\\\.|[^\`\\\\])*\`)|(\\b\\d[\\d_.]*\\b)|([A-Za-z_][A-Za-z0-9_]*)(\\s*\\()?`,
    'g',
  );
  const out: Token[] = [];
  let last = 0;
  let m: RegExpExecArray | null;
  const push = (kind: TokenKind, text: string) => text && out.push({ kind, text });
  while ((m = re.exec(src))) {
    push('plain', src.slice(last, m.index));
    if (m[1]) push('comment', m[1]);
    else if (m[2]) push('string', m[2]);
    else if (m[3]) push('number', m[3]);
    else if (m[4]) {
      if (kw.has(m[4])) push('keyword', m[4]);
      else if (m[5]) push('fn', m[4]);
      else push('plain', m[4]);
      if (m[5]) push('plain', m[5]);
    }
    last = m.index + m[0].length;
    if (m[0].length === 0) re.lastIndex++;
  }
  push('plain', src.slice(last));
  return out;
}
