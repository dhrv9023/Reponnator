import assert from 'node:assert/strict';
import { test } from 'node:test';
import { followJob, isFinal, MAX_MISSES, overall, pause, type JobState } from '../src/hooks/followJob.ts';

const state = (status: string, error: string | null = null): JobState => ({ status, error, repo_key: 'o__r' });
/** Answers in order; an Error is thrown. The last one is repeated. */
const backend = (answers: (JobState | Error)[]) => { let i = 0; return { calls: () => i, ask: async () => { const a = answers[Math.min(i++, answers.length - 1)]; if (a instanceof Error) throw a; return a; } }; };
const status = (code: number) => Object.assign(new Error(`HTTP ${code}`), { status: code });
const options = (ask: () => Promise<JobState>) => ({ ask, seen: () => undefined, stopped: () => false, wait: async () => undefined });

test('a finished job gives its repository', async () => {
  assert.equal(await followJob(options(backend([state('running'), state('complete')]).ask), 'parse'), 'o__r');
});

test('a failed job gives its own error', async () => {
  await assert.rejects(followJob(options(backend([state('failed', 'No Python files')]).ask), 'parse'), /No Python files/);
  await assert.rejects(followJob(options(backend([state('failed')]).ask), 'parse'), /parse job failed/);
});

test('lost requests and server errors do not end a running job', async () => {
  const lost = Array.from({ length: MAX_MISSES - 1 }, () => new TypeError('Failed to fetch'));
  const b = backend([state('running'), ...lost, state('running'), ...lost.slice(1), status(503), state('complete')]);
  assert.equal(await followJob(options(b.ask), 'chunk'), 'o__r');
});

test('a silent backend is reported after the last try', async () => {
  const b = backend([new TypeError('Failed to fetch')]), missed: number[] = [];
  await assert.rejects(followJob({ ...options(b.ask), missed: (n) => missed.push(n) }, 'chunk'), /stopped answering/);
  assert.equal(b.calls(), MAX_MISSES);
  assert.equal(missed.length, MAX_MISSES - 1);
});

test('a job that does not exist ends at once', async () => {
  const b = backend([status(404)]);
  await assert.rejects(followJob(options(b.ask), 'chunk'), /404/);
  assert.equal(b.calls(), 1);
  assert.deepEqual([404, 422, 408, 429, 500, undefined].map(isFinal), [true, true, false, false, false, false]);
});

test('nothing is asked or reported after stopping', async () => {
  let stopped = false, seen = 0;
  const b = backend([state('running')]);
  const result = followJob({ ask: b.ask, seen: () => { seen += 1; stopped = true; }, stopped: () => stopped, wait: async () => undefined }, 'chunk');
  const first = await Promise.race([result, new Promise((r) => setTimeout(() => r('still waiting'), 20))]);
  assert.deepEqual([first, seen, b.calls()], ['still waiting', 1, 1]);
});

test('the wait grows and stays short, and stages share one scale', () => {
  assert.ok(pause(0) < pause(1) && pause(50) === 4000);
  assert.deepEqual([overall('ingest', 100), overall('parse', 0), overall('parse', 100), overall('chunk', 100), overall('story', 100)], [30, 30, 55, 80, 100]);
});
