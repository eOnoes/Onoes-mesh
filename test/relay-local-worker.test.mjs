import test from 'node:test';
import assert from 'node:assert/strict';

import { createRelayLocalWorker } from '../public/relay-local-worker.mjs';

// ---------- small fake DOM ----------

class FakeClassList {
  constructor() { this.set = new Set(); }
  add(c) { this.set.add(c); }
  contains(c) { return this.set.has(c); }
}

class FakeEl {
  constructor(tag) {
    this.tagName = String(tag).toUpperCase();
    this.children = [];
    this.textContent = '';
    this.attributes = {};
    this.style = {};
    this.disabled = false;
    this.type = '';
    this.handlers = new Map();
    this.classList = new FakeClassList();
  }
  append(...els) { for (const e of els) this.children.push(e); }
  appendChild(e) { this.children.push(e); return e; }
  replaceChildren(...els) {
    // Real replaceChildren REPLACES all children, clearing entirely on no args.
    this.children = [...els];
  }
  setAttribute(k, v) { this.attributes[k] = v; }
  addEventListener(type, fn) {
    if (!this.handlers.has(type)) this.handlers.set(type, []);
    this.handlers.get(type).push(fn);
  }
  dispatch(type, event = {}) {
    const list = this.handlers.get(type) || [];
    return list.map((fn) => fn(event));
  }
  // Recursively collect the textContent of this subtree.
  allText() {
    let out = this.textContent;
    for (const c of this.children) out += '\n' + c.allText();
    return out;
  }
}

function makeFakeDocument(focusSpy) {
  return {
    createElement(tag) {
      const el = new FakeEl(tag);
      Object.defineProperty(el, 'focus', {
        value: () => { focusSpy.count += 1; },
        enumerable: false,
      });
      return el;
    },
  };
}

class FakeDialog extends FakeEl {
  constructor() {
    super('dialog');
    this.open = false;
    this.showModalCalls = 0;
    this.closeCalls = 0;
  }
  showModal() {
    this.showModalCalls += 1;
    this.open = true;
  }
  close() {
    this.closeCalls += 1;
    if (this.open) {
      this.open = false;
      this.dispatch('close');
    }
  }
}

function flush() {
  return new Promise((resolve) => setImmediate(resolve));
}

function makeFixture({ timeoutMs = 8000, handler = null } = {}) {
  const focusSpy = { count: 0 };
  const document = makeFakeDocument(focusSpy);
  const root = new FakeDialog();
  const button = new FakeEl('button');
  const calls = [];
  let requestCount = 0;
  const request = (path, opts) => {
    requestCount += 1;
    calls.push({ path, opts });
    return handler ? handler(path, opts, requestCount) : Promise.resolve(baseDto());
  };
  const panel = createRelayLocalWorker({ root, button, request, document, timeoutMs });
  return { panel, root, button, calls, focusSpy, request, get requestCount() { return requestCount; } };
}

// ---------- DTO helpers ----------

function baseDto(overrides = {}) {
  return {
    schema: 'onoes-relay-local-worker/v1',
    configured: true,
    available: true,
    workerLiveness: 'UNKNOWN',
    retryAuthorized: false,
    automaticApply: false,
    functionalTestsVerified: false,
    source: 'local_worker_record',
    taskId: 'task-01',
    leasePresent: false,
    ...overrides,
  };
}

function terminalDto(status, overrides = {}) {
  return baseDto({
    recordedStatus: status,
    modelTasks: 2,
    changedFiles: ['src/app.js', 'docs/readme.txt'],
    checks: 'STATIC_AND_CONTENT_ONLY',
    ...overrides,
  });
}

// A nonterminal DTO must NOT carry terminal-only fields.
function statusDto(status) {
  if (status === 'READY_FOR_REVIEW' || status === 'CHECKS_FAILED') {
    return terminalDto(status);
  }
  return baseDto({ recordedStatus: status });
}

function openPanel(f) {
  f.panel.setAvailable(true);
  f.button.dispatch('click');
}

function findButtonByText(node, text) {
  if (node.tagName === 'BUTTON' && node.textContent === text) return node;
  for (const c of node.children) {
    const found = findButtonByText(c, text);
    if (found) return found;
  }
  return null;
}

function rootDetails(node) {
  if (node.tagName === 'DETAILS') return node;
  for (const c of node.children) {
    const found = rootDetails(c);
    if (found) return found;
  }
  return null;
}

// ---------- tests ----------

test('constructor and availability changes never request; closed refresh is a no-op', async () => {
  const f = makeFixture();
  assert.equal(f.requestCount, 0);
  f.panel.setAvailable(true);
  f.panel.refresh();
  f.panel.clear();
  f.panel.setAvailable(true);
  f.panel.refresh();
  assert.equal(f.requestCount, 0);
  assert.equal(f.root.showModalCalls, 0);
  assert.equal(f.root.open, false);
});

test('open button is disabled while unavailable and enabled once available', async () => {
  const f = makeFixture();
  assert.equal(f.button.disabled, true, 'open button disabled initially');
  assert.equal(f.button.textContent, 'Local coder', 'menu label stays compact');
  f.panel.setAvailable(true);
  assert.equal(f.button.disabled, false, 'open button enabled after availability');
  f.panel.setAvailable(true, true); // paused
  assert.equal(f.button.disabled, true, 'open button disabled while paused');
  f.panel.setAvailable(true, false); // resume
  assert.equal(f.button.disabled, false, 'open button enabled after resume');
  f.panel.clear(); // lost access
  assert.equal(f.button.disabled, true, 'open button disabled after lost access');
  f.panel.setAvailable(true);
  assert.equal(f.button.disabled, false, 'open button enabled again once access is restored');
});

test('available click opens dialog and performs exactly one GET; explicit refresh reads again', async () => {
  const f = makeFixture();
  openPanel(f);
  assert.equal(f.root.showModalCalls, 1);
  assert.equal(f.root.open, true);
  assert.equal(f.requestCount, 1);
  assert.equal(f.calls[0].path, '/api/relay/local-worker');
  assert.equal(f.calls[0].opts.method, 'GET');
  assert.ok(f.calls[0].opts.signal);
  await flush();
  f.panel.refresh();
  assert.equal(f.requestCount, 2);
});

test('unavailable click does nothing', async () => {
  const f = makeFixture();
  f.button.dispatch('click');
  assert.equal(f.root.showModalCalls, 0);
  assert.equal(f.requestCount, 0);
});

test('all five status labels render with unknown activity and no manual focus', async () => {
  const labels = [
    ['NO_RECORDED_RESULT', 'No saved result'],
    ['INCOMPLETE', 'Report incomplete'],
    ['HELD', 'Needs supervisor check'],
    ['READY_FOR_REVIEW', 'Ready for review'],
    ['CHECKS_FAILED', 'Checks failed'],
  ];
  for (const [status, label] of labels) {
    const f = makeFixture({ handler: () => Promise.resolve(statusDto(status)) });
    openPanel(f);
    await flush();
    const text = f.root.allText();
    assert.ok(text.includes(label), `missing label for ${status}`);
    assert.ok(text.includes('Worker activity: not verified.'));
    assert.ok(text.includes('task-01'));
    assert.equal(f.focusSpy.count, 0);
  }
});

test('toolbar class is on the toolbar div, not the root dialog', async () => {
  const f = makeFixture();
  assert.equal(f.root.classList.contains('workroom-sheet-toolbar'), false,
    'root dialog must not carry the toolbar class');
  const toolbar = f.root.children.find((c) => c.tagName === 'DIV' && c.children.some((b) => b.tagName === 'BUTTON'));
  assert.ok(toolbar, 'toolbar div containing buttons must exist');
  assert.ok(toolbar.classList.contains('workroom-sheet-toolbar'),
    'toolbar div must carry the toolbar class');
});

test('terminal DTO renders attempts, changed files in collapsed details', async () => {
  const f = makeFixture({ handler: () => Promise.resolve(terminalDto('READY_FOR_REVIEW')) });
  openPanel(f);
  await flush();
  const text = f.root.allText();
  assert.ok(text.includes('2 recorded model attempt(s).'));
  assert.ok(text.includes('Changed files (reported)'));
  assert.ok(text.includes('src/app.js'));
  assert.ok(text.includes('docs/readme.txt'));
  assert.ok(text.includes('Saved file checks need independent Nims review.'));
  assert.ok(text.includes('This view does not start/retry work.'));
  const details = rootDetails(f.root);
  assert.ok(details, 'expected native details element');
  assert.notEqual(details.open, true, 'details must be collapsed by default');
});

test('terminal with empty changed file list shows no-files line', async () => {
  const f = makeFixture({ handler: () => Promise.resolve(terminalDto('CHECKS_FAILED', { changedFiles: [] })) });
  openPanel(f);
  await flush();
  assert.ok(f.root.allText().includes('No changed files recorded.'));
});

test('extra unrelated keys including secrets are ignored, never rendered', async () => {
  const dto = baseDto({
    recordedStatus: 'HELD',
    instruction: 'SECRET-DO-NOT-LEAK',
    stdout: 'raw-output-secret',
    error: 'stack-trace-secret',
    pathConfig: '/etc/private/config',
  });
  const f = makeFixture({ handler: () => Promise.resolve(dto) });
  openPanel(f);
  await flush();
  const text = f.root.allText();
  assert.ok(text.includes('Needs supervisor check'));
  for (const secret of ['SECRET-DO-NOT-LEAK', 'raw-output-secret', 'stack-trace-secret', '/etc/private/config']) {
    assert.ok(!text.includes(secret), `secret leaked: ${secret}`);
  }
});

test('not-connected DTO shows not-connected note', async () => {
  const f = makeFixture({ handler: () => Promise.resolve({
    schema: 'onoes-relay-local-worker/v1',
    configured: false,
    available: false,
    workerLiveness: 'UNKNOWN',
    retryAuthorized: false,
    automaticApply: false,
    functionalTestsVerified: false,
  }) });
  openPanel(f);
  await flush();
  assert.ok(f.root.allText().includes('Local worker reports are not connected yet.'));
});

test('configured but unavailable DTO shows generic unavailable', async () => {
  const f = makeFixture({ handler: () => Promise.resolve({
    schema: 'onoes-relay-local-worker/v1',
    configured: true,
    available: false,
    workerLiveness: 'UNKNOWN',
    retryAuthorized: false,
    automaticApply: false,
    functionalTestsVerified: false,
  }) });
  openPanel(f);
  await flush();
  const text = f.root.allText();
  assert.ok(text.includes('No local worker report is available right now.'));
  assert.ok(!text.includes('task-'));
});

test('invalid DTOs are rejected with the generic failure note', async () => {
  const bad = [
    null,
    undefined,
    'string',
    42,
    {},
    baseDto({ schema: 'other/v2' }),
    baseDto({ configured: false, available: true }),
    baseDto({ available: 'yes' }),
    baseDto({ workerLiveness: 'ALIVE' }),
    baseDto({ retryAuthorized: true }),
    baseDto({ automaticApply: true }),
    baseDto({ functionalTestsVerified: true }),
    baseDto({ source: 'other_source' }),
    baseDto({ taskId: 'BAD_TASK' }),
    baseDto({ taskId: 'task-01', leasePresent: 'yes', recordedStatus: 'HELD' }),
    baseDto({ recordedStatus: 'NOT_A_STATUS' }),
    // Nonterminal carrying terminal-only fields.
    baseDto({ recordedStatus: 'HELD', modelTasks: 1 }),
    baseDto({ recordedStatus: 'INCOMPLETE', changedFiles: [] }),
    baseDto({ recordedStatus: 'NO_RECORDED_RESULT', checks: 'STATIC_AND_CONTENT_ONLY' }),
    // Terminal field violations.
    terminalDto('READY_FOR_REVIEW', { modelTasks: 0 }),
    terminalDto('READY_FOR_REVIEW', { modelTasks: 3 }),
    terminalDto('READY_FOR_REVIEW', { modelTasks: 1.5 }),
    terminalDto('READY_FOR_REVIEW', { checks: 'FULL_TESTS' }),
    terminalDto('READY_FOR_REVIEW', { changedFiles: ['a', 'b', 'c', 'd', 'e'] }),
    terminalDto('READY_FOR_REVIEW', { changedFiles: ['a.js', 'a.js'] }),
    terminalDto('READY_FOR_REVIEW', { changedFiles: ['../escape.js'] }),
    terminalDto('READY_FOR_REVIEW', { changedFiles: ['./x.js'] }),
    terminalDto('READY_FOR_REVIEW', { changedFiles: ['C:/secret.js'] }),
    terminalDto('READY_FOR_REVIEW', { changedFiles: ['src\\app.js'] }),
    terminalDto('READY_FOR_REVIEW', { changedFiles: ['src/'] }),
    terminalDto('READY_FOR_REVIEW', { changedFiles: [''] }),
    terminalDto('READY_FOR_REVIEW', { changedFiles: ['a\nb.js'] }),
    terminalDto('READY_FOR_REVIEW', { changedFiles: ['x'.repeat(257) + '.js'] }),
  ];
  for (const dto of bad) {
    const f = makeFixture({ handler: () => Promise.resolve(dto) });
    openPanel(f);
    await flush();
    const text = f.root.allText();
    assert.ok(text.includes("Couldn't read the latest worker report. Refresh to try again."),
      `expected generic failure for DTO: ${JSON.stringify(dto)}`);
    assert.ok(!text.includes('task-01'));
  }
});

test('request rejection is sanitized to the generic failure note', async () => {
  const f = makeFixture({ handler: () => Promise.reject(new Error('private upstream error text')) });
  openPanel(f);
  await flush();
  const text = f.root.allText();
  assert.ok(text.includes("Couldn't read the latest worker report. Refresh to try again."));
  assert.ok(!text.includes('private upstream error text'));
});

test('busy state blocks duplicate concurrent reads', async () => {
  let resolveFirst;
  const f = makeFixture({
    handler: () => new Promise((resolve) => { resolveFirst = resolve; }),
  });
  openPanel(f);
  f.panel.refresh();
  f.panel.refresh();
  f.button.dispatch('click');
  assert.equal(f.requestCount, 1);
  resolveFirst(terminalDto('READY_FOR_REVIEW'));
  await flush();
  assert.equal(f.requestCount, 1);
});

test('clear aborts pending read, erases, closes; late reply ignored; restore does not auto-read', async () => {
  // Only the FIRST read stays pending; subsequent reads resolve with a fresh terminal DTO.
  const f = makeFixture({
    handler: (path, opts, n) => {
      if (n === 1) return new Promise(() => {});
      return Promise.resolve(terminalDto('READY_FOR_REVIEW'));
    },
  });
  openPanel(f);
  assert.equal(f.requestCount, 1);
  const signal = f.calls[0].opts.signal;
  f.panel.clear();
  assert.equal(signal.aborted, true);
  assert.equal(f.root.open, false);
  assert.ok(f.root.allText().includes('Local worker reports are not connected yet.'));
  f.panel.setAvailable(true);
  assert.equal(f.requestCount, 1); // restored, no auto-read
  assert.equal(f.button.disabled, false, 'open button re-enabled after restore');
  f.panel.refresh();
  assert.equal(f.requestCount, 1); // still closed: no read
  f.button.dispatch('click');
  assert.equal(f.requestCount, 2);
  await flush();
  assert.ok(f.root.allText().includes('Changed files (reported)'));
});

test('session availability false triggers clear semantics', async () => {
  const f = makeFixture({
    handler: () => new Promise(() => {}),
  });
  openPanel(f);
  const signal = f.calls[0].opts.signal;
  f.panel.setAvailable(false);
  assert.equal(signal.aborted, true);
  assert.equal(f.root.open, false);
  assert.equal(f.button.disabled, true, 'open button disabled after lost access');
});

test('closing via Back cancels and erases; reopening is fresh', async () => {
  // Only the FIRST read stays pending; the reopen read returns a valid terminal DTO.
  const f = makeFixture({
    handler: (path, opts, n) => {
      if (n === 1) return new Promise(() => {});
      return Promise.resolve(terminalDto('READY_FOR_REVIEW'));
    },
  });
  openPanel(f);
  const signal = f.calls[0].opts.signal;
  const closeBtn = findButtonByText(f.root, 'Back to chat');
  assert.ok(closeBtn, 'Back to chat button must exist');
  assert.equal(closeBtn.disabled, false, 'Back must be enabled while reading');
  closeBtn.dispatch('click');
  assert.equal(signal.aborted, true);
  assert.equal(f.root.open, false);
  const closeBtn2 = findButtonByText(f.root, 'Back to chat');
  assert.equal(closeBtn2.disabled, false, 'Back remains enabled after close');
  f.button.dispatch('click');
  assert.equal(f.requestCount, 2);
  await flush();
  assert.ok(f.root.allText().includes('2 recorded model attempt(s).'));
  assert.equal(f.focusSpy.count, 0);
});

test('pause cancels and erases, keeps Back usable, resume never auto-reads', async () => {
  // Only the FIRST read stays pending; the post-resume read returns a valid terminal DTO.
  const f = makeFixture({
    handler: (path, opts, n) => {
      if (n === 1) return new Promise(() => {});
      return Promise.resolve(terminalDto('READY_FOR_REVIEW'));
    },
  });
  openPanel(f);
  const signal = f.calls[0].opts.signal;
  f.panel.setAvailable(true, true); // paused
  assert.equal(signal.aborted, true);
  assert.ok(!f.root.allText().includes('Changed files (reported)'));
  assert.equal(f.root.open, true); // Back remains usable while paused
  const pausedCloseBtn = findButtonByText(f.root, 'Back to chat');
  assert.ok(pausedCloseBtn, 'Back must exist while paused');
  assert.equal(pausedCloseBtn.disabled, false, 'Back stays enabled while paused');
  assert.equal(f.button.disabled, true, 'open button disabled while paused');
  f.panel.setAvailable(true, false); // resume
  assert.equal(f.requestCount, 1); // resume never auto-reads
  const refreshBtn = findButtonByText(f.root, 'Refresh report');
  assert.ok(refreshBtn, 'Refresh report button must exist');
  assert.equal(refreshBtn.disabled, false, 'read controls usable after resume');
  refreshBtn.dispatch('click');
  assert.equal(f.requestCount, 2);
  await flush();
  assert.ok(f.root.allText().includes('2 recorded model attempt(s).'));
  assert.equal(f.focusSpy.count, 0);
});

test('timeout releases busy even when request ignores abort; late old reply cannot overwrite', async () => {
  const f = makeFixture({
    timeoutMs: 5,
    handler: () => new Promise(() => {}), // never resolves, ignores abort
  });
  openPanel(f);
  await new Promise((resolve) => setTimeout(resolve, 50));
  assert.ok(f.root.allText().includes("Couldn't read the latest worker report. Refresh to try again."));
  assert.equal(f.root.open, true); // timeout alone must not close the dialog
  const refreshBtn = findButtonByText(f.root, 'Refresh report');
  assert.equal(refreshBtn.disabled, false, 'Refresh must be clickable after timeout');
  refreshBtn.dispatch('click');
  assert.equal(f.requestCount, 2);
  assert.equal(f.calls[1].path, '/api/relay/local-worker');
  assert.notEqual(f.calls[1].opts.signal, f.calls[0].opts.signal);
});

test('late reply after timeout is ignored and cannot overwrite a fresh result', async () => {
  let resolveSlow;
  const f = makeFixture({
    timeoutMs: 5,
    handler: (path, opts, n) => {
      if (n === 1) return new Promise((resolve) => { resolveSlow = resolve; });
      return Promise.resolve(terminalDto('CHECKS_FAILED', { modelTasks: 1, changedFiles: ['fresh.js'] }));
    },
  });
  openPanel(f);
  await new Promise((resolve) => setTimeout(resolve, 50));
  // Old timed-out reply is ignored BEFORE a new read...
  resolveSlow(terminalDto('READY_FOR_REVIEW', { changedFiles: ['stale.js'] }));
  await flush();
  let text = f.root.allText();
  assert.ok(!text.includes('stale.js'), 'timed-out reply must not render before a new read');
  // ...and Refresh is clickable after timeout, so a fresh explicit read happens.
  const refreshBtn = findButtonByText(f.root, 'Refresh report');
  assert.equal(refreshBtn.disabled, false, 'Refresh must be clickable after timeout');
  refreshBtn.dispatch('click');
  await flush();
  text = f.root.allText();
  assert.ok(text.includes('fresh.js'), 'fresh read must render');
  assert.ok(!text.includes('stale.js'), 'old timed-out reply must not overwrite a fresh result');
});

test('reading note mentions saved report without raw errors', async () => {
  const f = makeFixture({
    handler: () => new Promise(() => {}), // pending forever
  });
  openPanel(f);
  const text = f.root.allText();
  assert.ok(text.includes('Reading saved worker report'), 'expected reading note while reading');
  assert.ok(!text.includes('Error'), 'no raw error text while reading');
  f.panel.clear(); // Retire this fixture's pending deadline.
});

test('missing root or button yields safe no-ops', async () => {
  const document = makeFakeDocument({ count: 0 });
  const noopPanel = createRelayLocalWorker({ root: null, button: null, request: () => { throw new Error('should not run'); }, document });
  assert.equal(typeof noopPanel.setAvailable, 'function');
  assert.equal(typeof noopPanel.clear, 'function');
  assert.equal(typeof noopPanel.refresh, 'function');
  noopPanel.setAvailable(true);
  noopPanel.clear();
  noopPanel.refresh();
  const document2 = makeFakeDocument({ count: 0 });
  const noopPanel2 = createRelayLocalWorker({ root: new FakeDialog(), button: null, request: () => { throw new Error('should not run'); }, document: document2 });
  noopPanel2.setAvailable(true);
  noopPanel2.refresh();
  noopPanel2.clear();
});

test('invalid timeoutMs yields safe no-ops', () => {
  const f = makeFixture({ timeoutMs: 0 });
  f.panel.setAvailable(true);
  f.button.dispatch('click');
  assert.equal(f.requestCount, 0);
  const f2 = makeFixture({ timeoutMs: 30001 });
  f2.panel.setAvailable(true);
  f2.button.dispatch('click');
  assert.equal(f2.requestCount, 0);
  const f3 = makeFixture({ timeoutMs: 8.5 });
  f3.panel.setAvailable(true);
  f3.button.dispatch('click');
  assert.equal(f3.requestCount, 0);
});

test('never claim live activity, retry or apply in rendered text', async () => {
  const f = makeFixture({ handler: () => Promise.resolve(terminalDto('READY_FOR_REVIEW')) });
  openPanel(f);
  await flush();
  const text = f.root.allText().toLowerCase();
  for (const forbidden of ['running', 'deployed', 'accepted', 'retry authorized', 'quiescent']) {
    assert.ok(!text.includes(forbidden), `forbidden claim leaked: ${forbidden}`);
  }
  assert.equal(f.root.allText().includes('Worker activity: not verified.'), true);
});
