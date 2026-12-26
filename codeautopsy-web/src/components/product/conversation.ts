/**
 * product/conversation.ts — the open conversation of each repository.
 *
 * Kept in this browser tab only (sessionStorage), so it survives a reload and a visit to another screen. It is stored with the time
 * the repository was fetched: after a new analysis the old answers cite old lines and are dropped. A question that is still being
 * answered when the reader leaves the page is finished here and shown when they come back; one question per repository at a time.
 */
import { apiClient, type QAResponse } from '../../api/client';

export interface Turn { question: string; response: QAResponse }
export interface Conversation { stamp: string; session?: string; turns: Turn[] }
export interface Pending { question: string; result: Promise<QAResponse>; stop: AbortController }

const MAX_TURNS = 30;
const key = (repoKey: string) => `codeautopsy:ask:${repoKey}`;
const inFlight = new Map<string, Pending>();

export function readConversation(repoKey: string, stamp: string): Conversation {
  try {
    const c = JSON.parse(sessionStorage.getItem(key(repoKey)) ?? 'null') as Conversation | null;
    if (c && c.stamp === stamp && Array.isArray(c.turns)) return c;
  } catch { /* unreadable: start again */ }
  return { stamp, turns: [] };
}

function save(repoKey: string, c: Conversation) {
  try { sessionStorage.setItem(key(repoKey), JSON.stringify(c)); } catch { /* storage full or off: the conversation lasts until the page closes */ }
}

export const forgetConversation = (repoKey: string) => { inFlight.get(repoKey)?.stop.abort(); inFlight.delete(repoKey); sessionStorage.removeItem(key(repoKey)); };
export const pendingQuestion = (repoKey: string) => inFlight.get(repoKey) ?? null;

export function askInConversation(repoKey: string, stamp: string, question: string): Pending {
  const stop = new AbortController();
  const result = apiClient.askQuestion(repoKey, question, readConversation(repoKey, stamp).session, stop.signal).then((response) => {
    if (inFlight.get(repoKey)?.stop === stop) {
      const c = readConversation(repoKey, stamp);
      save(repoKey, { stamp, session: response.session_id, turns: [...c.turns, { question, response }].slice(-MAX_TURNS) });
    }
    return response;
  }).finally(() => { if (inFlight.get(repoKey)?.stop === stop) inFlight.delete(repoKey); });
  const pending = { question, result, stop };
  inFlight.set(repoKey, pending);
  return pending;
}
