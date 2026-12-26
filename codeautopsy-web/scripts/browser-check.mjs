// Headless Chrome check of the Story page layout, browser history, story -> architecture -> source and Help chat traffic.
// No dependencies: drives Chrome over the DevTools protocol (needs Node 22+).
//
//   node scripts/browser-check.mjs <app url> <repo key with a generated story> [screenshot dir]
//   Fixture backend: `python -m tests.browser_server` in codeautopsy/, repo key acme__monorepo.
//
// The backend must be running. CHROME_PATH overrides the browser location.
import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const [appUrl, repo, shotDir] = process.argv.slice(2);
if (!appUrl || !repo) throw new Error('usage: browser-check.mjs <app url> <repo key> [screenshot dir]');
const chromePath = process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const profile = mkdtempSync(join(tmpdir(), 'ca-chrome-'));
const chrome = spawn(chromePath, ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${profile}`,
  '--no-first-run', '--hide-scrollbars=false', 'about:blank'], { stdio: 'ignore' });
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
  const requests = [];
  const errors = [];
  ws.onmessage = ({ data }) => {
    const msg = JSON.parse(data);
    if (msg.id) pending.get(msg.id)?.(msg);
    else if (msg.method === 'Network.requestWillBeSent') requests.push(msg.params.request);
    else if (msg.method === 'Network.requestWillBeSentExtraInfo') requests.push({ url: '', headers: msg.params.headers });
    else if (msg.method === 'Runtime.exceptionThrown') errors.push(msg.params.exceptionDetails.text);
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
  const waitFor = async (expression, ms = 20000) => {
    for (let t = 0; t < ms; t += 200) {
      if (await run(expression)) return true;
      await sleep(200);
    }
    return false;
  };
  await send('Page.enable');
  await send('Runtime.enable');
  await send('Network.enable');

  const layout = () => run(`(() => {
    const title = document.querySelector('.st-hero h1').getBoundingClientRect(), text = document.querySelector('.st-claim-text').getBoundingClientRect();
    return {
      vw: innerWidth, vh: innerHeight,
      overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      titleTop: Math.round(title.top), titleBottom: Math.round(title.bottom), readingWidth: Math.round(text.width),
      header: Math.round(document.querySelector('.app-header').getBoundingClientRect().bottom),
      animations: document.querySelector('.app').getAnimations({ subtree: true }).length,
      dark: document.documentElement.classList.contains('dark'),
    };
  })()`);

  const cases = [
    { name: 'desktop-dark', width: 1366, height: 768, theme: 'dark', mobile: false },
    { name: 'desktop-light', width: 1366, height: 768, theme: 'light', mobile: false },
    { name: 'mobile-dark', width: 390, height: 844, theme: 'dark', mobile: true },
    { name: 'mobile-light', width: 390, height: 844, theme: 'light', mobile: true },
  ];
  const storyUrl = `${appUrl}/?view=story&repo=${encodeURIComponent(repo)}`;
  for (const v of cases) {
    console.log(`--- ${v.name}`);
    await send('Emulation.setDeviceMetricsOverride', { width: v.width, height: v.height, deviceScaleFactor: 1, mobile: v.mobile });
    const boot = await send('Page.addScriptToEvaluateOnNewDocument', { source: `localStorage.setItem('theme','${v.theme}')` });
    await send('Page.navigate', { url: storyUrl });
    await sleep(300);
    const ready = await waitFor(`!!document.querySelector('.st-hero') && !!document.querySelector('.st-claim')`);
    check('story renders', ready);
    if (!ready) continue;
    await sleep(1500);
    const m = await layout();
    check('theme applied', m.dark === (v.theme === 'dark'));
    check('the title is below the header, inside the first viewport', m.titleTop >= m.header && m.titleBottom < m.vh, `top=${m.titleTop} header=${m.header}`);
    check('statements keep a readable line length', m.readingWidth <= 720, `${m.readingWidth}px`);
    check('nothing is animated', m.animations === 0, `${m.animations}`);
    check('no horizontal overflow', m.overflow <= 0, `overflow=${m.overflow}px`);
    const toc = await run(`(() => {
      const wide = document.querySelector('.st-toc-wide'), folded = document.querySelector('.st-toc-narrow');
      const shown = [wide, folded].filter((e) => getComputedStyle(e).display !== 'none');
      return { count: shown.length, folded: shown[0] === folded, links: shown[0].querySelectorAll('a').length, sections: document.querySelectorAll('.st-section').length };
    })()`);
    check('one table of contents with every section, folded on phones', toc.count === 1 && toc.folded === v.mobile && toc.links === toc.sections, JSON.stringify(toc));
    if (shotDir) {
      mkdirSync(shotDir, { recursive: true });
      const shot = await send('Page.captureScreenshot', { format: 'png' });
      writeFileSync(join(shotDir, `story-${v.name}.png`), Buffer.from(shot.data, 'base64'));
    }
    const scrolled = await run(`(async () => {
      document.querySelector('.st-end').scrollIntoView({ block: 'end', behavior: 'instant' });
      await new Promise((r) => setTimeout(r, 400));
      const r = document.querySelector('.st-end').getBoundingClientRect(), marked = document.querySelector('.st-toc-wide a[aria-current]');
      return { visible: r.top < innerHeight && r.bottom > 0, marked: marked?.textContent };
    })()`);
    check('scrolling reaches the end of the report', scrolled.visible, scrolled.marked);
    if (v.name === 'desktop-dark') {
      // Header navigation away and back.
      const click = (re) => run(`(() => { const b = [...document.querySelectorAll('button, a')].find((e) => ${re}.test(e.textContent)); if (b) b.click(); return !!b; })()`);
      const left = await click('/← Overview/') && await waitFor(`!document.querySelector('.st-root') && !!document.querySelector('.pd-files')`);
      const returned = left && await click('/^Detailed report$/') && await waitFor(`!!document.querySelector('.st-hero')`, 8000);
      check('the overview and the story lead to each other', returned);
    }
    await send('Page.removeScriptToEvaluateOnNewDocument', { identifier: boot.identifier });
  }

  console.log('--- history and story -> architecture navigation');
  await send('Emulation.setDeviceMetricsOverride', { width: 1366, height: 768, deviceScaleFactor: 1, mobile: false });
  const screen = () => run(`({ view: new URLSearchParams(location.search).get('view'), story: !!document.querySelector('.st-hero'),
    arch: !!document.querySelector('.ar-root, [class^="ar-"]') })`);
  const storyShown = () => waitFor(`!!document.querySelector('.st-hero')`, 10000);
  const press = (re) => run(`(() => { const b = [...document.querySelectorAll('button, a')].find((e) => ${re}.test(e.textContent.trim())); if (b) b.click(); return !!b; })()`);
  // Leave the app first: only then is the next entry a new one with no history.state, as for a visitor opening a link.
  await send('Page.navigate', { url: 'about:blank' });
  await sleep(300);
  await send('Page.navigate', { url: storyUrl });
  check('deep link to the story loads', await storyShown());
  check('navigate to another section', await press('/^Repositories$/') && await waitFor(`location.search.includes('view=repos') && !document.querySelector('.st-root')`));
  await run('history.back()');
  check('Back restores the story', await storyShown(), JSON.stringify(await screen()));
  await run('history.forward()');
  check('Forward restores the next page', await waitFor(`location.search.includes('view=repos') && !document.querySelector('.st-root')`, 8000));
  await send('Page.reload');
  await sleep(500);
  check('refreshing a deep link keeps the page', await waitFor(`location.search.includes('view=repos') && !document.querySelector('.st-root') && !!document.querySelector('h1')`, 8000));
  await run('history.back()');
  check('Back after a refresh restores the story', await storyShown());
  // claim -> evidence -> architecture node or relationship -> source
  const opened = await run(`(async () => {
    document.querySelectorAll('.st-evidence-toggle[aria-expanded="false"]').forEach((b) => b.click());
    await new Promise((r) => setTimeout(r, 300));
    const links = [...document.querySelectorAll('.st-claim .st-views button')];
    // a relationship link ("a -> b") if the story has one, else a node or entry point
    const pick = links.find((b) => b.textContent.includes('\u2192')) || links.find((b) => b.textContent.includes(' \u00b7 '));
    if (!pick) return null;
    pick.click();
    return pick.textContent;
  })()`);
  check('a claim offers an architecture link', !!opened, String(opened));
  const params = await run(`Object.fromEntries(new URLSearchParams(location.search))`);
  check('the link opens the architecture view with a node or relationship', params.view === 'architecture' && !!(String(opened).includes('\u2192') ? params.edge : params.node || params.entry), JSON.stringify(params));
  const shows = `!!document.querySelector(".ar-inline[aria-expanded]")`;
  check('the architecture workspace is on screen, not the story', await waitFor(`!document.querySelector('.st-root')`, 8000));
  check('the selected item offers its source', await waitFor(shows, 10000));
  await press("/^Show code$/");
  check('the original source lines are shown', await waitFor(`!!document.querySelector("pre.ar-code .hit")`, 10000));
  if (shotDir) {
    const shot = await send('Page.captureScreenshot', { format: 'png' });
    writeFileSync(join(shotDir, 'architecture-from-claim.png'), Buffer.from(shot.data, 'base64'));
  }
  await run('history.back()');
  check('Back from the architecture returns to the story', await storyShown());
  check('a fixture story says so', await run(`document.body.innerText.includes('Development fixture')`));

  console.log('--- help chat network');
  await send('Emulation.setDeviceMetricsOverride', { width: 1366, height: 768, deviceScaleFactor: 1, mobile: false });
  await send('Page.navigate', { url: appUrl });
  await waitFor(`!!document.querySelector('[aria-label="Help Chat"]')`);
  await run(`document.querySelector('[aria-label="Help Chat"]').click()`);
  const ask = `[...document.querySelectorAll('button')].find((b) => b.textContent.includes('Ask AI Support'))`;
  await waitFor(`!!${ask}`);
  await run(`${ask}.click()`);
  const hasInput = await waitFor(`!!document.querySelector('input[name="manualQuestion"]')`);
  check('help chat shows the question box', hasInput);
  if (hasInput) {
    await run(`(() => { const i = document.querySelector('input[name="manualQuestion"]'); i.value = 'What is CodeAutopsy?'; i.form.requestSubmit(); })()`);
    for (let i = 0; i < 50 && !requests.some((r) => r.url.endsWith('/api/help/ask')); i += 1) await sleep(200);
    await sleep(2500);
    check('question goes to the backend', requests.some((r) => r.url.endsWith('/api/help/ask') && r.method === 'POST'));
    const reply = await run(`document.querySelector('.help-chat-widget-root').innerText`);
    console.log(`      chat shows: ${JSON.stringify(reply.split('\n').filter(Boolean).slice(-4))}`);
  }
  const hosts = [...new Set(requests.filter((r) => r.url.startsWith('http')).map((r) => new URL(r.url).host))];
  check('no request goes to a model provider', !requests.some((r) => /groq\.com|generativelanguage\.googleapis/.test(r.url)), `hosts: ${hosts.join(', ')}`);
  check('no request carries an Authorization header', !requests.some((r) => Object.keys(r.headers || {}).some((h) => h.toLowerCase() === 'authorization')));
  check('no uncaught page errors', errors.length === 0, errors.slice(0, 3).join(' | '));
  ws.close();
} finally {
  chrome.kill();
}
console.log(failures ? `${failures} check(s) failed` : 'all checks passed');
process.exitCode = failures ? 1 : 0;
