import test from 'node:test';
import assert from 'node:assert/strict';
import {createMindRecallView} from '../public/mind-workspace.mjs';

// Focused UI interaction tests for the Onoes-Mind search keyboard contract.
// Real module only (../public/mind-workspace.mjs); no server imports, network, timers or new packages.

class FakeElement {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.events = {};
    this.style = {};
    this.value = '';
    this.hidden = false;
    this.disabled = false;
    this.textContent = '';
    this.attributes = {};
  }
  setAttribute(name, value) { this.attributes[name] = value; }
  removeAttribute(name) { delete this.attributes[name]; }
  addEventListener(name, fn) { this.events[name] = fn; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
}

const STATUS = {configured: true, source: 'canonical_ledger'};
const SNAPSHOT = {schema: 'onoes-mind-recall/v1', source: 'canonical_ledger', requestId: 'synthetic', observedAt: 'synthetic', records: []};

function makeEvent(overrides = {}) {
  const event = {
    key: '',
    isComposing: false,
    repeat: false,
    defaultPrevented: false,
    preventDefault() { this.defaultPrevented = true; },
    ...overrides,
  };
  return event;
}

function makeFixture({status = STATUS, snapshot = SNAPSHOT, recallImpl} = {}) {
  const doc = {createElement: tag => new FakeElement(tag)};
  const root = new FakeElement('div');
  const calls = [];
  const request = (path, init) => {
    calls.push({path, init: init || null});
    if (path === '/api/mind/status') return Promise.resolve(status);
    if (path === '/api/mind/recall') return recallImpl ? recallImpl(init) : Promise.resolve(snapshot);
    return Promise.reject(Error(`Unexpected request path: ${path}`));
  };
  const view = createMindRecallView({root, request, doc});
  const section = root.children[0];
  const [heading, check, label, query, read, clear, state, results] = section.children;
  return {view, root, section, heading, check, label, query, read, clear, state, results, calls, request};
}

function recallCalls(fx) {
  return fx.calls.filter(call => call.path === '/api/mind/recall');
}

function statusCalls(fx) {
  return fx.calls.filter(call => call.path === '/api/mind/status');
}

// Explicit successful connection check so Enter can proceed past the guards.
async function connectReader(fx) {
  fx.view.setAvailable(true);
  await fx.check.events.click();
}

test('query input carries search type and enterkeyhint; initial state and input-only edits trigger no recall', async () => {
  const fx = makeFixture();
  assert.equal(fx.query.attributes.type, 'search');
  assert.equal(fx.query.attributes.enterkeyhint, 'search');
  assert.equal(fx.query.disabled, true);
  assert.equal(fx.read.disabled, true);
  assert.equal(fx.clear.disabled, true);
  assert.equal(fx.results.children.length, 0);

  // Input-only before any connection check: no recall, no status check.
  fx.query.value = 'padded query';
  await fx.query.events.input();
  assert.equal(recallCalls(fx).length, 0);
  assert.equal(statusCalls(fx).length, 0);

  // Reader connected, then typing alone still triggers no recall.
  await connectReader(fx);
  assert.equal(recallCalls(fx).length, 0);
  fx.query.value = 'edited query';
  await fx.query.events.input();
  assert.equal(recallCalls(fx).length, 0);
  assert.equal(statusCalls(fx).length, 1);
});

test('Enter on padded query after explicit connection check performs exactly one trimmed POST recall with default prevented', async () => {
  const fx = makeFixture();
  await connectReader(fx);
  assert.equal(statusCalls(fx).length, 1);

  fx.query.value = '  shared decision  ';
  await fx.query.events.input();
  const event = makeEvent({key: 'Enter'});
  await fx.query.events.keydown(event);

  assert.equal(event.defaultPrevented, true);
  assert.equal(fx.query.disabled, false);
  assert.equal(fx.check.disabled, false);
  const recalls = recallCalls(fx);
  assert.equal(recalls.length, 1);
  assert.equal(recalls[0].path, '/api/mind/recall');
  assert.equal(recalls[0].init.method, 'POST');
  assert.deepEqual(JSON.parse(recalls[0].init.body), {query: 'shared decision', limit: 8});
  assert.equal(fx.state.textContent, 'Memory snapshot retrieved. Read again for corrections or deletion updates.');
  assert.equal(fx.results.children.length, 2); // Source note plus explicit no-matches message.
  assert.match(fx.results.children[0].textContent, /Source: Onoes-Mind canonical ledger/);
});

test('Read button click still works on another edited query with the same request contract', async () => {
  const fx = makeFixture();
  await connectReader(fx);

  fx.query.value = 'shared decision';
  await fx.query.events.input();
  const enter = makeEvent({key: 'Enter'});
  await fx.query.events.keydown(enter);
  assert.equal(recallCalls(fx).length, 1);

  fx.query.value = '  second query  ';
  await fx.query.events.input();
  await fx.read.events.click();
  const recalls = recallCalls(fx);
  assert.equal(recalls.length, 2);
  assert.equal(recalls[1].path, '/api/mind/recall');
  assert.equal(recalls[1].init.method, 'POST');
  assert.deepEqual(JSON.parse(recalls[1].init.body), {query: 'second query', limit: 8});
  assert.equal(fx.state.textContent, 'Memory snapshot retrieved. Read again for corrections or deletion updates.');
  assert.equal(fx.calls.length, 3);
});

test('Enter performs no recall when access unavailable, reader unchecked, source unverified, or query whitespace-only', async () => {
  // Access unavailable: setAvailable(false) leaves everything disabled.
  const offline = makeFixture();
  offline.view.setAvailable(false);
  const offlineEnter = makeEvent({key: 'Enter'});
  await offline.query.events.keydown(offlineEnter);
  assert.equal(offline.calls.length, 0);

  // Access available but reader never explicitly checked.
  const unchecked = makeFixture();
  unchecked.view.setAvailable(true);
  unchecked.query.value = 'shared decision';
  await unchecked.query.events.input();
  await unchecked.query.events.keydown(makeEvent({key: 'Enter'}));
  assert.equal(unchecked.calls.length, 0);

  // Explicit check against an unknown source: status call allowed, but no recall.
  const unknown = makeFixture({status: {configured: true, source: 'unverified_store'}});
  await connectReader(unknown);
  assert.equal(statusCalls(unknown).length, 1);
  assert.equal(recallCalls(unknown).length, 0);
  assert.equal(unknown.query.disabled, true);
  unknown.query.value = 'shared decision';
  await unknown.query.events.input();
  await unknown.query.events.keydown(makeEvent({key: 'Enter'}));
  assert.equal(recallCalls(unknown).length, 0);
  assert.equal(statusCalls(unknown).length, 1);

  // Whitespace-only query with a healthy connection.
  const blank = makeFixture();
  await connectReader(blank);
  blank.query.value = '   ';
  await blank.query.events.input();
  await blank.query.events.keydown(makeEvent({key: 'Enter'}));
  assert.equal(recallCalls(blank).length, 0);
});

test('other keys, IME composition and key repeat trigger no recall', async () => {
  const fx = makeFixture();
  await connectReader(fx);
  fx.query.value = 'shared decision';
  await fx.query.events.input();

  await fx.query.events.keydown(makeEvent({key: 'a'}));
  await fx.query.events.keydown(makeEvent({key: 'Enter', isComposing: true}));
  await fx.query.events.keydown(makeEvent({key: 'Enter', repeat: true}));
  assert.equal(recallCalls(fx).length, 0);

  // A genuine non-composing, non-repeat Enter on the same fresh fixture still reads,
  // proving the guards above did not leave the view busy or otherwise blocked.
  const real = makeEvent({key: 'Enter'});
  await fx.query.events.keydown(real);
  assert.equal(real.defaultPrevented, true);
  assert.equal(recallCalls(fx).length, 1);
  assert.deepEqual(JSON.parse(recallCalls(fx)[0].init.body), {query: 'shared decision', limit: 8});
});

test('pending Enter followed by another Enter and a button click yields exactly one recall, then normal completion', async () => {
  let resolveSnapshot;
  const pending = new Promise(resolve => { resolveSnapshot = resolve; });
  const fx = makeFixture({recallImpl: () => pending});
  await connectReader(fx);
  fx.query.value = 'shared decision';
  await fx.query.events.input();

  const first = makeEvent({key: 'Enter'});
  const firstDone = fx.query.events.keydown(first);
  assert.equal(first.defaultPrevented, true);
  assert.equal(recallCalls(fx).length, 1);

  // Duplicate attempts while the first read is still pending.
  const duplicateEnter = makeEvent({key: 'Enter'});
  await fx.query.events.keydown(duplicateEnter);
  await fx.read.events.click();
  assert.equal(recallCalls(fx).length, 1);

  resolveSnapshot(SNAPSHOT);
  await firstDone;
  assert.equal(recallCalls(fx).length, 1);
  assert.equal(fx.results.children.length, 2); // Source note plus explicit no-matches message.
  assert.equal(fx.state.textContent, 'Memory snapshot retrieved. Read again for corrections or deletion updates.');
  assert.equal(fx.query.disabled, false);
  assert.equal(fx.check.disabled, false);
});

test('access lost mid-read discards the late reply; restoring availability requires a fresh reader check before Enter reads again', async () => {
  let resolveSnapshot;
  const pending = new Promise(resolve => { resolveSnapshot = resolve; });
  const fx = makeFixture({recallImpl: () => pending});
  await connectReader(fx);
  fx.query.value = 'shared decision';
  await fx.query.events.input();
  const firstDone = fx.query.events.keydown(makeEvent({key: 'Enter'}));
  assert.equal(recallCalls(fx).length, 1);

  // Access disappears while the read is in flight.
  fx.view.setAvailable(false);
  assert.equal(fx.query.value, '');
  assert.equal(fx.query.disabled, true);
  assert.equal(fx.check.disabled, true);
  assert.equal(fx.results.children.length, 0);

  // Late reply arrives and must stay discarded.
  resolveSnapshot(SNAPSHOT);
  await firstDone;
  assert.equal(fx.results.children.length, 0);
  assert.equal(fx.calls.length, 2); // One status check and the original recall.
  assert.doesNotMatch(fx.state.textContent, /snapshot retrieved/);

  // Restoring availability: Enter alone must not read; an explicit check comes first.
  fx.view.setAvailable(true);
  fx.query.value = 'shared decision';
  await fx.query.events.input();
  await fx.query.events.keydown(makeEvent({key: 'Enter'}));
  assert.equal(recallCalls(fx).length, 1);
  assert.equal(statusCalls(fx).length, 1);
  assert.equal(fx.calls.length, 2); // One status check and the original recall.

  await connectReader(fx);
  assert.equal(statusCalls(fx).length, 2);
  await fx.query.events.keydown(makeEvent({key: 'Enter'}));
  assert.equal(recallCalls(fx).length, 2);
  assert.deepEqual(JSON.parse(recallCalls(fx)[1].init.body), {query: 'shared decision', limit: 8});
  assert.equal(fx.state.textContent, 'Memory snapshot retrieved. Read again for corrections or deletion updates.');
  assert.equal(fx.calls.length, 4); // Two explicit status checks and two recalls.
});
