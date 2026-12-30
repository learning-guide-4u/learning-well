// Tests the main flows from end to end: the real server, the built screens and a real browser.
// Only the language model is a stand-in, so nothing leaves the computer and nothing costs money.
//
// It needs no test library. Edge and Chrome can be controlled over a WebSocket, and Node has one.
// Run "npm.cmd run build" first. Then: npm.cmd run e2e
import { spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const SERVER = fileURLToPath(new URL('../../server/', import.meta.url));
const PORT = 8391;
const MODEL_PORT = 8392;
const PAGE = `http://127.0.0.1:${PORT}`;
const PATIENCE_MS = 20_000;
const KEYS = { Enter: 13, Escape: 27, Tab: 9 };
const programs = [];
const folders = [];

const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
function newFolder(name) {
  folders.push(mkdtempSync(join(tmpdir(), `lumi-e2e-${name}-`)));
  return folders.at(-1);
}
/** Repeats a question until its answer is not empty. */
async function until(what, ask) {
  const end = Date.now() + PATIENCE_MS;
  for (;;) {
    const answer = await ask();
    if (answer) return answer;
    if (Date.now() > end) throw new Error(`Waited in vain for: ${what}`);
    await pause(100);
  }
}

// The stand-in for a language model. It speaks the language of OpenAI.

function startModel() {
  const server = createServer(async (request, response) => {
    let text = '';
    for await (const part of request) text += part;
    if (request.method === 'GET')
      return response.end('{"object":"list","data":[{"id":"stand-in"}]}');
    const { messages } = JSON.parse(text);
    const asked = JSON.stringify(messages.at(-1).content ?? '');
    if (messages.at(-1).role === 'user' && asked.includes('long story')) return tell(response);
    const isRouting = JSON.stringify(messages[0].content).includes('which assistant');
    const delta = isRouting
      ? {
          content: JSON.stringify({
            parts: [{ assistant: 'tasks', part: 'Add a task', why: 'It is about a task' }],
            missing: '',
          }),
        }
      : messages.at(-1).role === 'user' && asked.includes('Add')
        ? {
            tool_calls: [
              {
                index: 0,
                id: 'call-1',
                type: 'function',
                function: { name: 'add_task', arguments: '{"title":"Water the plants"}' },
              },
            ],
          }
        : { content: 'It is on your list now.' };
    const send = (values) => response.write(`data: ${JSON.stringify(values)}\n\n`);
    response.writeHead(200, { 'Content-Type': 'text/event-stream' });
    const end = delta.tool_calls ? 'tool_calls' : 'stop';
    send({ id: '1', choices: [{ index: 0, delta: { role: 'assistant', ...delta } }] });
    send({ id: '1', choices: [{ index: 0, delta: {}, finish_reason: end }] });
    send({ id: '1', choices: [], usage: { prompt_tokens: 900, completion_tokens: 40 } });
    response.end('data: [DONE]\n\n');
  });
  /** Writes for about 12 seconds, a few words at a time. */
  async function tell(response) {
    response.writeHead(200, { 'Content-Type': 'text/event-stream' });
    for (let number = 1; number <= 400 && !response.destroyed; number += 1) {
      const delta = { role: 'assistant', content: `Part ${number} **goes on**, ` };
      response.write(`data: ${JSON.stringify({ id: '1', choices: [{ index: 0, delta }] })}\n\n`);
      await pause(30);
    }
    response.end('data: [DONE]\n\n');
  }
  return new Promise((resolve) => server.listen(MODEL_PORT, '127.0.0.1', () => resolve(server)));
}

// The real server, with a folder of its own

let environment;
function startLumi() {
  const own = ['Scripts/python.exe', 'bin/python'].map((name) => join(SERVER, '.venv', name));
  const python = own.find(existsSync) ?? 'python';
  environment ??= {
    ...process.env,
    LUMI_HOME: newFolder('home'),
    LUMI_API_PORT: String(PORT),
    LLM_API_KEY: 'only-for-tests',
    LLM_BASE_URL: `http://127.0.0.1:${MODEL_PORT}/v1`,
    LLM_MODEL: 'stand-in',
  };
  const options = { cwd: SERVER, env: environment, stdio: 'ignore' };
  spawnSync(python, ['-m', 'app', 'setup'], options);
  programs.push(spawn(python, ['-m', 'app', 'run'], options));
  return until('the server', () =>
    fetch(`${PAGE}/health`).then(
      ({ ok }) => ok,
      () => false,
    ),
  );
}
async function stop(program) {
  const ended = new Promise((resolve) => program.once('exit', resolve));
  // On Windows, the Python of a virtual environment is a small program that starts the real one.
  if (process.platform === 'win32') spawnSync('taskkill', ['/pid', program.pid, '/T', '/F']);
  else program.kill();
  await ended;
}

// The browser

const PLACES = [
  process.env.BROWSER_PATH,
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  '/usr/bin/google-chrome',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
];

async function startBrowser() {
  const path = PLACES.find((place) => place && existsSync(place));
  if (!path) throw new Error('No Edge or Chrome was found. Put its path into BROWSER_PATH.');
  const profile = newFolder('browser');
  const flags = ['--headless=new', '--remote-debugging-port=0', '--no-first-run', '--disable-sync'];
  programs.push(spawn(path, [...flags, `--user-data-dir=${profile}`, 'about:blank']));
  const file = join(profile, 'DevToolsActivePort');
  const port = await until(
    'the browser',
    () => existsSync(file) && readFileSync(file, 'utf8').split('\n')[0],
  );
  const pages = await until('a page', async () => {
    const found = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
    return found.find(({ type }) => type === 'page');
  });
  const socket = new WebSocket(pages.webSocketDebuggerUrl);
  await new Promise((resolve) => socket.addEventListener('open', resolve, { once: true }));
  const waiting = new Map();
  const problems = [];
  let number = 0;
  socket.addEventListener('message', ({ data }) => {
    const { id, result, error, method, params } = JSON.parse(data);
    if (method === 'Runtime.exceptionThrown') problems.push(params.exceptionDetails.text);
    if (!waiting.has(id)) return;
    const [resolve, reject] = waiting.get(id);
    waiting.delete(id);
    if (error) reject(new Error(error.message));
    else resolve(result);
  });
  const send = (method, params = {}) =>
    new Promise((resolve, reject) => {
      waiting.set(++number, [resolve, reject]);
      socket.send(JSON.stringify({ id: number, method, params }));
    });
  for (const part of ['Page', 'Runtime', 'DOM', 'Accessibility']) await send(`${part}.enable`);

  /** Runs a function in the page, and returns its result. */
  async function run(work, ...values) {
    const expression = `(${work})(...${JSON.stringify(values)})`;
    const { result, exceptionDetails: problem } = await send('Runtime.evaluate', {
      expression,
      awaitPromise: true,
      returnByValue: true,
    });
    if (problem) throw new Error(problem.exception?.description ?? problem.text);
    return result.value;
  }
  /** Finds what a screen reader would find: by its role and its name. */
  const find = (role, name) =>
    until(`${role} “${name}”`, async () => {
      try {
        const { root } = await send('DOM.getDocument');
        const { nodes } = await send('Accessibility.queryAXTree', {
          backendNodeId: root.backendNodeId,
          role,
          accessibleName: name,
        });
        return nodes.find(({ ignored }) => !ignored)?.backendDOMNodeId;
      } catch {
        return null; // The page is just being drawn.
      }
    });
  async function click(role, name) {
    const node = { backendNodeId: await find(role, name) };
    await send('DOM.scrollIntoViewIfNeeded', node);
    const [[x1, y1, x2, , , y3]] = (await send('DOM.getContentQuads', node)).quads;
    const place = { x: (x1 + x2) / 2, y: (y1 + y3) / 2, button: 'left', clickCount: 1 };
    await send('Input.dispatchMouseEvent', { type: 'mousePressed', ...place });
    await send('Input.dispatchMouseEvent', { type: 'mouseReleased', ...place });
  }
  async function press(key) {
    const values = { key, code: key, windowsVirtualKeyCode: KEYS[key] };
    const text = key === 'Enter' ? { text: '\r' } : {};
    await send('Input.dispatchKeyEvent', { type: 'keyDown', ...values, ...text });
    await send('Input.dispatchKeyEvent', { type: 'keyUp', ...values });
  }
  /** Replaces the text of a field. */
  async function type(name, text) {
    await send('DOM.focus', { backendNodeId: await find('textbox', name) });
    await run(() => document.activeElement.select());
    await send('Input.insertText', { text });
  }
  const see = (text) =>
    until(`the text “${text}”`, () =>
      run((words) => document.body.innerText.includes(words), text),
    );
  async function open(path) {
    await send('Page.navigate', { url: PAGE + path });
    await until(path, () =>
      run((wanted) => window.location.pathname === wanted, path.split('?')[0]),
    );
  }
  const resize = (width, height) =>
    send('Emulation.setDeviceMetricsOverride', {
      width,
      height,
      deviceScaleFactor: 1,
      mobile: false,
    });
  return { send, run, find, click, press, type, see, open, resize, problems };
}

/** Calls the server directly, to prepare something that takes long. */
async function call(method, path, body, session = '') {
  const isText = typeof body === 'string';
  const response = await fetch(`${PAGE}/api/v1${path}`, {
    method,
    headers: {
      'Content-Type': isText ? 'application/octet-stream' : 'application/json',
      Authorization: `Bearer ${session}`,
    },
    body: isText || !body ? body : JSON.stringify(body),
  });
  if (!response.ok) throw new Error(`${path}: ${await response.text()}`);
  return response.json();
}
const readToken = () =>
  readFileSync(join(environment.LUMI_HOME, '.env'), 'utf8').match(/TOKEN=(\S+)/)[1];

/** A calendar file with so many events that its import takes a while. */
function calendar(name, count) {
  const events = Array.from({ length: count }, (_, number) => {
    const day = String((number % 28) + 1).padStart(2, '0');
    const time = `203001${day}T${String(number % 24).padStart(2, '0')}0000Z`;
    const title = `SUMMARY:${name} ${number}`;
    return `BEGIN:VEVENT\nUID:${name}-${number}\nDTSTART:${time}\n${title}\nEND:VEVENT\n`;
  });
  return `BEGIN:VCALENDAR\nVERSION:2.0\n${events.join('')}END:VCALENDAR\n`;
}

/** The design allows this long from a key or click until the screen has changed. The shared computers of
 * GitHub are much slower than a laptop, so there it only finds a screen that is stuck. */
const MOST_DELAY_MS = process.env.CI ? 1000 : 200;

// The tests. They follow each other like a day with Lumi.

const axe = readFileSync(new URL('../node_modules/axe-core/axe.min.js', import.meta.url), 'utf8');
const SCREENS = [
  '/',
  '/chat',
  '/tasks',
  '/calendar',
  '/workflows',
  '/usage',
  '/monitoring',
  '/monitoring/quality',
  '/settings',
];

const TESTS = {
  'a wrong token is explained, and the right one signs in': async (browser) => {
    await browser.open('/tasks');
    await browser.type('Backend address', `127.0.0.1:${PORT}`);
    await browser.type('Access token', 'wrong-token-with-enough-letters');
    await browser.press('Enter');
    await browser.see('rejected');
    await browser.type('Access token', readToken());
    await browser.click('button', 'Connect');
    await browser.find('heading', 'Tasks'); // The screen that was asked for at first.
  },
  'a task is added with the keyboard, and is there after a reload': async (browser) => {
    await browser.click('button', 'New task');
    await browser.type('Title', 'Call the bank');
    await browser.press('Enter');
    await browser.see('Call the bank');
    await browser.open('/tasks');
    await browser.see('Call the bank');
  },
  'an assistant adds a task, and its run is found with time and cost': async (browser) => {
    await browser.open('/');
    await browser.type('Ask anything', 'Add a task to water the plants');
    await browser.press('Enter');
    await browser.see('It is on your list now.');
    await browser.open('/tasks');
    await browser.see('Water the plants');
    await browser.open('/monitoring');
    await browser.see('Answer in a chat');
    await browser.run(() =>
      document.querySelector('[aria-label^="Show Answer in a chat"]').click(),
    );
    await browser.find('region', 'The run you looked for');
    const text = await browser.run(() => document.querySelector('main').innerText);
    if (text.includes('plants')) throw new Error('The run shows private text');
  },
  'a stopped backend is noticed, and everything goes on after it is back': async (browser) => {
    await stop(programs.shift());
    await browser.see('Backend not reachable.');
    const waits = startLumi();
    programs.unshift(programs.pop());
    await waits;
    await until('the end of the warning', () =>
      browser.run(() => !document.body.innerText.includes('Backend not reachable.')),
    );
    await browser.open('/tasks');
    await browser.see('Water the plants');
  },
  'typing and clicking stay quick while a reply and two imports are under way': async (browser) => {
    const { access_token: session } = await call('POST', '/session', { api_token: readToken() });
    const running = async () => (await call('GET', '/jobs?status=running', null, session)).jobs;
    await browser.open('/chat');
    await browser.type('Message', 'Tell me a long story');
    for (const name of ['first', 'second']) {
      const text = calendar(name, 5000);
      const file = { save_id: crypto.randomUUID(), name: `${name}.ics`, modified_at: 0 };
      const upload = { ...file, size: text.length };
      const { id } = await call('POST', '/uploads', upload, session);
      await call('PUT', `/uploads/${id}/piece?start=0`, text, session);
    }
    await browser.press('Enter');
    await browser.see('Part 5 ');
    await browser.run(() => {
      window.delays = [];
      new PerformanceObserver((list) => {
        for (const { interactionId, duration } of list.getEntries())
          if (interactionId) window.delays.push(duration);
      }).observe({ type: 'event', durationThreshold: 16 });
    });
    await browser.send('DOM.focus', { backendNodeId: await browser.find('textbox', 'Message') });
    for (const text of 'and then what happened to them') {
      await browser.send('Input.dispatchKeyEvent', { type: 'keyDown', key: text, text });
      await browser.send('Input.dispatchKeyEvent', { type: 'keyUp', key: text });
      await pause(60);
    }
    const jobs = await running();
    if (jobs.length < 2) throw new Error(`Only ${jobs.length} imports were still running`);
    await browser.click('button', 'Stop'); // Fails if the reply has ended already.
    await browser.see('Stopped by you');
    await pause(300);
    const typed = await browser.run(() => document.querySelector('textarea').value);
    if (typed !== 'and then what happened to them') throw new Error(`Letters are lost: ${typed}`);
    const delays = await browser.run(() => window.delays);
    if (!delays.length) throw new Error('Nothing was measured');
    const slowest = Math.max(...delays);
    if (slowest > MOST_DELAY_MS) throw new Error(`The slowest answer took ${slowest} ms`);
    console.log(`        ${delays.length} keys and clicks, the slowest took ${slowest} ms`);
  },
  'on a phone, the menu is behind one button and works with the keyboard': async (browser) => {
    await browser.resize(360, 740);
    await browser.open('/tasks');
    await browser.click('button', 'Menu');
    await browser.find('dialog', 'Lumi');
    await browser.press('Escape');
    await browser.click('button', 'Menu');
    await browser.click('link', 'Notes');
    await browser.find('heading', 'Notes');
    await browser.resize(1366, 768);
  },
  'no screen has an accessibility problem, in any look': async (browser) => {
    for (const look of ['light', 'dark', 'contrast']) {
      await browser.run((name) => window.localStorage.setItem('lumi.theme', name), look);
      for (const path of SCREENS) {
        await browser.open(path);
        await until('the screen', () =>
          browser.run(() => document.querySelector('main')?.innerText.length > 40),
        );
        await pause(400); // Colours fade in.
        await browser.send('Runtime.evaluate', { expression: axe });
        const found = await browser.run(async () =>
          (await window.axe.run()).violations.flatMap(({ id, nodes }) =>
            nodes.map(({ target }) => `${id}: ${target}`),
          ),
        );
        if (found.length) throw new Error(`${path} (${look})\n  ${found.join('\n  ')}`);
      }
    }
  },
};

const model = await startModel();
let failed = 0;
try {
  await startLumi();
  const browser = await startBrowser();
  await browser.resize(1366, 768);
  for (const [name, test] of Object.entries(TESTS)) {
    const begin = performance.now();
    try {
      await test(browser);
      if (browser.problems.length) throw new Error(browser.problems.splice(0).join('\n'));
      console.log(`ok      ${name} (${((performance.now() - begin) / 1000).toFixed(1)} s)`);
    } catch (error) {
      failed += 1;
      console.log(`FAILED  ${name}\n${error.message}`);
      if (process.env.SHOW) console.log(await browser.run(() => document.body.innerText));
    }
  }
} finally {
  await Promise.all(programs.map(stop));
  model.close();
  model.closeAllConnections();
  await pause(500);
  for (const folder of folders)
    rmSync(folder, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
}
console.log(failed ? `${failed} failed.` : 'All flows work.');
process.exitCode = failed ? 1 : 0;
