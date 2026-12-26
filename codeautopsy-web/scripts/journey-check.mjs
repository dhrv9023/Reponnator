// Headless Chrome walk through the product journey against a real running backend: submit -> analysis stages ->
// overview -> source panel -> question -> follow-up -> citation -> reload -> secondary views -> failures -> narrow screen.
// No dependencies: drives Chrome over the DevTools protocol (needs Node 22+).
//
//   node scripts/journey-check.mjs <app url> <public GitHub repo url> [screenshot dir] [other analysed repo key] [question] [follow-up]
// The two questions have to fit the repository; the defaults fit pallets/itsdangerous.
//
// It downloads that repository through the backend, so point the backend at a throwaway CODEAUTOPSY_DATA_ROOT.
import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const [appUrl, repoUrl, shotDir, otherKey, question = 'How is a signature verified?', followUp = 'Which exception does that raise when it fails?'] = process.argv.slice(2);
if (!appUrl || !repoUrl) throw new Error('usage: journey-check.mjs <app url> <repo url> [screenshot dir]');
const [owner, name] = repoUrl.replace(/\/$/, '').split('/').slice(-2);
const key = `${owner}__${name}`;
const chromePath = process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const profile = mkdtempSync(join(tmpdir(), 'ca-chrome-'));
const chrome = spawn(chromePath, ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${profile}`, '--no-first-run', 'about:blank'], { stdio: 'ignore' });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let failures = 0;
const check = (label, ok, detail = '') => {
  if (!ok) failures += 1;
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${label}${detail ? `  (${detail})` : ''}`);
};

try {
  const portFile = join(profile, 'DevToolsActivePort');
  for (let i = 0; i < 100 && !existsSync(portFile); i += 1) await sleep(100);
  const port = readFileSync(portFile, 'utf8').split('\n')[0];
  const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  const ws = new WebSocket(targets.find((t) => t.type === 'page').webSocketDebuggerUrl);
  await new Promise((r) => { ws.onopen = r; });
  let seq = 0;
  const pending = new Map();
  const posts = [];
  const errors = [];
  ws.onmessage = ({ data }) => {
    const msg = JSON.parse(data);
    if (msg.id) pending.get(msg.id)?.(msg);
    else if (msg.method === 'Network.requestWillBeSent' && msg.params.request.method === 'POST') posts.push(new URL(msg.params.request.url).pathname);
    else if (msg.method === 'Runtime.exceptionThrown') errors.push(msg.params.exceptionDetails.exception?.description || msg.params.exceptionDetails.text);
  };
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    seq += 1;
    pending.set(seq, (m) => (m.error ? reject(new Error(`${method}: ${m.error.message}`)) : resolve(m.result)));
    ws.send(JSON.stringify({ id: seq, method, params }));
  });
  const run = async (expression) => {
    const r = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
    return r.result.value;
  };
  const waitFor = async (expression, ms = 30000) => {
    for (let t = 0; t < ms; t += 250) {
      if (await run(expression)) return true;
      await sleep(250);
    }
    return false;
  };
  const text = () => run('document.body.innerText');
  const has = (s, ms) => waitFor(`document.body.innerText.includes(${JSON.stringify(s)})`, ms);
  const press = (label) => run(`(() => { const b = [...document.querySelectorAll('button, a')].find((e) => e.textContent.trim().startsWith(${JSON.stringify(label)}) && !e.disabled && e.offsetParent !== null); if (b) b.click(); return !!b; })()`);
  const type = (selector, value) => run(`(() => { const i = document.querySelector(${JSON.stringify(selector)}); const set = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(i), 'value').set; set.call(i, ${JSON.stringify(value)}); i.dispatchEvent(new Event('input', { bubbles: true })); })()`);
  const params = () => run('Object.fromEntries(new URLSearchParams(location.search))');
  const shot = async (file) => {
    if (!shotDir) return;
    mkdirSync(shotDir, { recursive: true });
    await sleep(600);
    const s = await send('Page.captureScreenshot', { format: 'png' }).catch(async () => { await sleep(1000); return send('Page.captureScreenshot', { format: 'png' }); });      // Chrome can refuse one while it repaints
    writeFileSync(join(shotDir, `${file}.png`), Buffer.from(s.data, 'base64'));
  };
  const go = async (query) => { await send('Page.navigate', { url: `${appUrl}/${query}` }); await sleep(400); };
  const overflow = () => run('document.documentElement.scrollWidth - document.documentElement.clientWidth');
  const size = (width, height, mobile) => send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile });
  await send('Page.enable');
  await send('Runtime.enable');
  await send('Network.enable');
  await size(1366, 850, false);

  console.log('--- submission');
  await go('');
  check('home loads', await waitFor(`!!document.querySelector('#repo-url-input')`));
  await type('#repo-url-input', 'https://example.com/x/y');
  await press('Analyse Repo');
  check('a non-GitHub address is refused with a reason', await has('not a GitHub repository', 3000));
  check('nothing was submitted for it', !posts.includes('/api/repos/ingest'));
  await type('#repo-url-input', repoUrl);
  await press('Analyse Repo');
  check('the analysis screen shows the stages', await has('Fetching repository', 5000));
  check('the address carries the repository', (await params()).source === repoUrl);
  await shot('01-analysis-running');
  const settled = await waitFor(`location.search.includes('view=overview') || document.body.innerText.includes('Retry unfinished stages')`, 600000);
  const stages = await run(`[...document.querySelectorAll('.pd-stage')].map((e) => e.className.replace('pd-stage ', '') + ': ' + e.innerText.replace(/\\n+/g, ' | '))`);
  console.log(stages.map((s) => `      ${s}`).join('\n'));
  check('the pipeline settles', settled);
  check('no percentage is shown', !/\d+%/.test(await run(`document.querySelector('.pd-stage-list')?.innerText || ''`)));
  check('no language model is needed for the analysis', !posts.includes('/api/story'));
  check('one ingest request per submission', posts.filter((p) => p === '/api/repos/ingest').length === 1, `posts: ${posts.join(' ')}`);
  await shot('02-analysis-finished');
  if (!(await params()).view.startsWith('overview')) await press('Open the overview');

  console.log('--- overview');
  const NO_FILES = 'Nothing in the code shows which file to read first';      // a small library outside Python can have no entry point to name
  const ready = `!!document.querySelector('.pd-files') || document.body.innerText.includes(${JSON.stringify(NO_FILES)})`;
  check('overview shows the repository', await waitFor(ready) && (await params()).repo === key);
  const overview = await text();
  const commit = await run(`document.querySelector('.pd-head a')?.href.split('/tree/')[1] || ''`);
  check('overview shows the analysed commit', /^[0-9a-f]{40}$/.test(commit), commit);
  const listsFiles = await run(`!!document.querySelector('.pd-files')`);
  const headings = ['What this project does', 'Technology stack', 'Start here: important files', 'How it works', 'Project structure'];
  const order = headings.filter((h) => h !== headings[4] || overview.includes(h)).map((h) => overview.indexOf(h));      // no folders, no structure section
  check(`overview has its ${order.length} parts in order`, order.every((at, i) => at >= 0 && (!i || at > order[i - 1])), order.join(' '));
  check('it lists at most ten files', await run(`document.querySelectorAll('.pd-files > li').length <= 10`));
  check('the header offers two screens', await run(`[...document.querySelectorAll('.app-header > .app-links a')].map((e) => e.textContent).join('|')`) === 'Overview|Ask your Codebase');
  check('no internal names are shown', !/RepoBlueprint|Repponator|Evidence graph|Fact ledger|pipeline/i.test(overview));
  check('no horizontal overflow', (await overflow()) <= 0);
  await shot('03-overview');

  console.log('--- source panel');
  if (!listsFiles) console.log('SKIP  no important files are listed, and the page says so');
  else {
  await run(`(() => { const b = document.querySelector('.pd-files button'); b.focus(); b.click(); })()`);
  check('an important file opens beside the page', await waitFor(`!!document.querySelector('.sp pre div')`) && await run(`!!document.querySelector('.pd-files')`));
  check('the panel names the file', await run(`document.querySelector('.sp h2').textContent.startsWith(document.querySelector('.pd-files button').textContent)`));
  check('its GitHub link is pinned to the commit', await run(`document.querySelector('.sp-head a').href.startsWith('https://github.com/${owner}/${name}/blob/${commit}/')`));
  check('focus moves into the panel', await run(`document.querySelector('.sp').contains(document.activeElement)`));
  await shot('04-source-panel');
  await send('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Escape', code: 'Escape', windowsVirtualKeyCode: 27 });
  check('Escape closes it and returns focus', await waitFor(`!document.querySelector('.sp')`, 2000) && await run(`document.activeElement === document.querySelector('.pd-files button')`));
  }
  await send('Page.reload');
  await sleep(500);
  check('reloading the overview keeps it', await waitFor(ready) && (await params()).repo === key);

  console.log('--- questions');
  await press('Ask your codebase');
  check('the ask page names the repository', await has(`Answers come only from ${owner}/${name}`));
  const usable = () => waitFor(`!!document.querySelector('textarea') && !document.querySelector('textarea').disabled`);
  check('the question box becomes usable', await usable());
  const submit = () => run(`document.querySelector('.pd-ask button[type=submit]').click()`);
  const turns = () => run(`document.querySelectorAll('.pd-anchor').length`);
  const ask = async (question) => { const n = await turns(); await type('textarea', question); await submit(); return waitFor(`document.querySelectorAll('.pd-anchor').length > ${n} || !!document.querySelector('.pd-note.error')`, 90000); };
  check('what the project does is answered', await ask('What does this project do?') && await run(`!!document.querySelector('.pd-cites.numbered')`));
  check('a question about the code is answered', await ask(question) && (await turns()) === 2);
  const sources = await run(`[...document.querySelectorAll('.pd-anchor:last-of-type .pd-cites button')].map((e) => e.textContent)`);
  check('the answer cites places', sources.length > 0, sources.join(', '));
  const cited = `(() => { const l = [...document.querySelectorAll('.pd-cites button')]; const b = l[l.length - 1]; const m = b.textContent.match(/:(\\d+)(?:-(\\d+))?$/); return { text: b.textContent, start: Number(m?.[1]), end: Number(m?.[2] ?? m?.[1]) }; })()`;
  const c = await run(cited);
  await run(`(() => { const l = [...document.querySelectorAll('.pd-cites button')]; l[l.length - 1].closest('details')?.setAttribute('open', ''); l[l.length - 1].click(); })()`);
  check('a citation opens its lines', await waitFor(`!!document.querySelector('.sp .hit')`, 10000));
  const hits = await run(`[...document.querySelectorAll('.sp .hit span')].map((e) => Number(e.textContent))`);
  check('exactly the cited lines are marked', hits[0] === c.start && hits.at(-1) === c.end, `${c.text} -> ${hits[0]}-${hits.at(-1)}`);
  await shot('05-answer-and-source');
  await press('Close');
  check('closing it keeps the conversation', (await turns()) === 2 && !(await run(`!!document.querySelector('.sp')`)));
  check('a follow-up is answered', await ask(followUp) && (await turns()) === 3);
  await shot('06-follow-up');
  await send('Page.reload');
  check('the conversation survives a reload', await waitFor(`document.querySelectorAll('.pd-anchor').length === 3`));
  await press('Overview');
  await waitFor(ready);
  await press('Ask your codebase');
  check('and a visit to the overview', await waitFor(`document.querySelectorAll('.pd-anchor').length === 3`));
  if (otherKey) {
    await go(`?view=workspace&repo=${otherKey}`);
    check('another repository has its own conversation', await has(otherKey.replace('__', '/')) && await usable() && (await turns()) === 0);
    await go(`?view=workspace&repo=${key}`);
    await waitFor(`document.querySelectorAll('.pd-anchor').length === 3`);
  }
  await type('textarea', 'Explain step by step how the most important module works.');
  await submit();
  await sleep(3000);
  check('a real question can be stopped while the model works', await press('Stop') && await has('No answer was kept', 1000) && !(await run(`!!document.querySelector('.pd-status.run')`)));
  check('its question is kept to edit, and can be followed by another at once', await run(`document.querySelector('textarea').value`) !== '' && await ask(question) && (await turns()) === 4);
  await sleep(4000);
  check('no answer to the stopped question arrives later', (await turns()) === 4);
  await press('New conversation');
  check('a new conversation starts empty', (await turns()) === 0 && await run(`Object.keys(sessionStorage).every((k) => !k.includes('ask:'))`));

  console.log('--- answers that are not answers');
  // the page is given a prepared backend reply, to see how it is explained; the backend's own behaviour is tested in tests/test_qa_conversation.py
  const reply = (body, status = 200) => run(`window.__fetch ??= window.fetch; window.fetch = (u, o) => String(u).endsWith('/api/qa') ? ${body === 'offline' ? `Promise.reject(new TypeError('Failed to fetch'))` : body === 'hang' ? `new Promise((_, no) => o.signal.addEventListener('abort', () => no(new DOMException('', 'AbortError'))))` : `Promise.resolve(new Response(${JSON.stringify(JSON.stringify(body))}, { status: ${status} }))`} : window.__fetch(u, o); true`);
  const base = { session_id: 'abcdef12', tokens_used: 1, confidence: 'low' };
  const place = { filename: 'a.py', line_start: 1, line_end: 2, snippet: null, named: false, chunk_id: 'x' };
  await reply({ ...base, mode: 'evidence_only', reason: 'timeout', answer: 'x', citations: [place] });
  await ask('one?');
  check('a timeout is explained, and what was found is not called an answer', await has('took too long', 3000) && await has('Not an answer', 1000));
  await reply({ ...base, mode: 'evidence_only', reason: 'model_missing', answer: 'x', citations: [] });
  await ask('two?');
  check('a missing local model is explained', await has('is not installed', 3000));
  await reply({ ...base, mode: 'evidence_only', reason: 'key_refused', answer: 'x', citations: [] });
  await ask('and?');
  check('a refused key is explained, and that no other model was asked', await has('refused the key', 3000) && await has('No other model was asked', 1000));
  await reply({ ...base, mode: 'evidence_only', reason: 'model_unavailable', answer: 'x', citations: [] });
  await ask('three?');
  check('an unavailable model is explained', await has('never sent to a cloud service', 3000));
  await reply({ ...base, mode: 'insufficient', answer: 'Insufficient context. Suggested queries: [x]', citations: [] });
  await ask('four?');
  check('a refusal is plain and has no sources', await has('Not enough evidence.', 3000) && !(await run(`!!document.querySelector('.pd-anchor:last-of-type .pd-cites') || document.body.innerText.includes('Suggested queries')`)));
  // a cloud model is configured: the page says what would leave this computer before it is sent
  await run(`window.__asked = []; window.__fetch ??= window.fetch; window.fetch = (u, o) => { if (!String(u).endsWith('/api/qa')) return window.__fetch(u, o); const b = JSON.parse(o.body); window.__asked.push(b.cloud_consent ?? null);
    return Promise.resolve(b.cloud_consent === 'gemini/m' ? new Response(JSON.stringify(${JSON.stringify({ ...base, mode: 'answer', answer: 'Cloud text.', citations: [place] })}), { status: 200 })
      : new Response(JSON.stringify({ error: 'CloudConsentRequired', message: 'Your question and code will be sent to Google.', status_code: 428, cloud_model: 'gemini/m' }), { status: 428 })); }`);
  const shown = await turns();
  await type('textarea', 'cloud?');
  await submit();
  check('a cloud model is announced before anything is sent', await has('This question would leave your computer.', 3000) && await has('will be sent to Google', 1000) && (await turns()) === shown);
  await shot('07-cloud-notice');
  await press('Do not send');
  check('declining sends nothing and keeps the question', await has('Nothing was sent.', 1000) && await run(`document.querySelector('textarea').value`) === 'cloud?' && await run(`window.__asked.join()`) === '');
  await submit();
  await has('This question would leave your computer.', 3000);
  await press('Send to the cloud model');
  check('agreeing sends it, and the next question does not ask again', await has('Cloud text.', 3000) && await ask('again?') && await run(`window.__asked.slice(-2).join()`) === 'gemini/m,gemini/m');
  await run(`sessionStorage.removeItem('codeautopsy:cloud-consent')`);
  await reply({ error: 'InternalServerError', message: 'Traceback xyz' }, 500);
  await ask('five?');
  check('a server error keeps the question and shows no internals', await has('Your question is kept', 3000) && !(await text()).includes('Traceback') && await run(`document.querySelector('textarea').value`) === 'five?');
  await reply('offline');
  await ask('six?');
  check('a network failure is explained', await has('The backend does not answer.', 3000));
  await reply('hang');
  await type('textarea', 'seven?');
  await submit();
  check('a running question can be stopped', await waitFor(`[...document.querySelectorAll('button')].some((b) => b.textContent === 'Stop')`, 2000) && await press('Stop') && await has('No answer was kept', 2000));
  await reply({ ...base, mode: 'clarify', answer: 'I am not sure what you mean by “it”: `a` or `b`?', citations: [] });
  await ask('eight?');
  check('an unclear follow-up is asked about, without warnings', await has('I am not sure what you mean', 3000) && !(await run(`!!document.querySelector('.pd-anchor:last-of-type .pd-note')`)));
  await shot('07-not-an-answer');
  await press('New conversation');

  console.log('--- secondary views');
  await go(`?view=overview&repo=${key}`);
  await waitFor(ready);
  await press('Structure and dependency map');
  check('the dependency map opens from the overview', await waitFor(`!!document.querySelector('.ar-root')`) && (await params()).repo === key);
  for (const label of ['Application Flow', 'Dependency Explorer']) {
    await press(label);
    check(`${label} renders`, await waitFor(`!document.querySelector('.ar-loading') && !!document.querySelector('.ar-stage > *')`, 15000));
  }
  await press('Key Files');
  check('key files are listed', await waitFor(`!!document.querySelector('.kf-row')`, 15000));
  await press('← Overview');
  check('it leads back to the overview', await waitFor(ready));
  await press('Detailed report');
  check('the detailed report opens from the overview', await waitFor(`!!document.querySelector('.st-root h1')`) && (await params()).repo === key);
  await press('Repositories');
  check('the repositories page lists it as analysed', await waitFor(`[...document.querySelectorAll('.pd-table tbody tr')].some((r) => r.innerText.includes(${JSON.stringify(`${owner}/${name}`)}) && r.innerText.includes('Analysed'))`, 8000));
  await run(`document.querySelector('[aria-label=${JSON.stringify(`Open ${owner}/${name}`)}]').click()`);
  check('a repository opens from the list', await waitFor(ready) && (await params()).repo === key);

  console.log('--- states');
  await go('?view=overview&repo=nobody__nothing');
  check('an unknown repository is explained', await has('has not been analysed'));
  await go('?view=workspace&repo=nobody__nothing');
  check('and on the ask page', await has('has not been analysed') && await run(`document.querySelector('textarea').disabled`));
  await send('Network.setBlockedURLs', { urls: ['health', 'repos', 'architecture', 'jobs'].map((p) => `*/api/${p}*`) });
  await go(`?view=overview&repo=${key}`);
  check('an unreachable backend is explained', await has('The backend does not answer'));
  await send('Network.setBlockedURLs', { urls: [] });
  await press('Try again');
  check('retry recovers', await waitFor(ready));
  const before = posts.length;
  await go(`?view=ingestion&source=${encodeURIComponent(repoUrl)}`);
  check('resubmitting a finished repository settles again', await waitFor(`location.search.includes('view=overview') || document.body.innerText.includes('Retry unfinished stages')`, 120000), posts.slice(before).join(' '));
  await go(`?view=ingestion&source=${encodeURIComponent('https://github.com/codeautopsy-no-such-owner/none')}`);
  check('a failed analysis says so and offers a retry', await has('Retry unfinished stages', 60000) && await has('Failed'));
  await shot('08-failed-analysis');
  await go('?view=ingestion');
  const idle = posts.length;
  await sleep(1500);
  check('an analysis link without a repository starts nothing', posts.length === idle && await run(`!!document.querySelector('#repo-url-input')`));
  check('home lists the analysed repository', await has(`${owner}/${name}`, 5000));

  console.log('--- narrow screen');
  await size(390, 844, true);
  for (const [view, ready] of [['overview', 'Start here'], ['workspace', `Answers come only from`], ['story', name], ['architecture', 'Dependency Explorer']]) {
    await go(`?view=${view}&repo=${key}`);
    check(`${view} renders on a phone`, await has(ready));
    check(`${view} has no horizontal overflow`, (await overflow()) <= 0, `${await overflow()}px`);
    await shot(`09-mobile-${view}`);
  }
  await go(`?view=overview&repo=${key}`);
  await waitFor(ready);
  if (listsFiles) {
  await run(`document.querySelector('.pd-files button').click()`);
  check('the source covers the phone screen', await waitFor(`!!document.querySelector('.sp pre')`) && await run(`document.querySelector('.sp').getBoundingClientRect().width === innerWidth && document.querySelector('.app-main').inert`));
  await shot('11-mobile-source');
  await press('Close');
  check('and gives the page back', await waitFor(`!document.querySelector('.sp') && !document.querySelector('.app-main').inert`, 2000));
  }
  await run(`document.querySelector('[aria-label="Open menu"]').click()`);
  await sleep(500);
  await shot('10-mobile-menu');
  await run(`[...document.querySelectorAll('#app-menu a')].find((e) => e.textContent === 'Ask your Codebase').click()`);
  check('the mobile menu reaches Ask your Codebase', await waitFor(`location.search.includes('view=workspace')`, 3000));

  check('no uncaught page errors', errors.length === 0, errors.slice(0, 3).join(' | '));
  ws.close();
} finally {
  chrome.kill();
}
console.log(failures ? `${failures} check(s) failed` : 'all checks passed');
process.exitCode = failures ? 1 : 0;
