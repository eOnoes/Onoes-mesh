// Focused tests for the optional collapsed decisions/lessons sections on Mind handoff cards.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createMindRecallView } from '../public/mind-workspace.mjs';

class FakeElement {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.style = {};
    this.attributes = new Map();
    this.listeners = new Map();
    this.value = '';
    this.textContent = '';
  }
  append(...nodes) { for (const n of nodes) this.children.push(n); }
  replaceChildren(...nodes) { this.children = [...nodes]; }
  setAttribute(name, value) { this.attributes.set(name, String(value)); }
  removeAttribute(name) { this.attributes.delete(name); }
  addEventListener(type, handler) {
    if (!this.listeners.has(type)) this.listeners.set(type, []);
    this.listeners.get(type).push(handler);
  }
  dispatch(type, event = {}) {
    for (const handler of this.listeners.get(type) || []) handler(event);
  }
}

function makeDocument() {
  return { createElement: tag => new FakeElement(tag) };
}

function collect(node, out = []) {
  for (const child of node.children) { out.push(child); collect(child, out); }
  return out;
}

function texts(node) {
  return collect(node).map(n => n.textContent).filter(t => typeof t === 'string' && t.length);
}

function detailsNodes(node) {
  return collect(node).filter(n => n.tag === 'details');
}

function summaryLabels(node) {
  return collect(node).filter(n => n.tag === 'summary').map(n => n.textContent);
}

function handoffPayload(overrides = {}) {
  return {
    schema: 'onoes-handoff/v1',
    project_id: 'proj-handoff-sec',
    handoff_id: 'handoff-card-01',
    author: 'worker_alpha',
    revision: 3,
    objective: 'Ship the handoff card sections',
    next_action: 'Verify the readable card',
    ...overrides
  };
}

function handoffRecord(overrides = {}) {
  return {
    record_id: 'rec-701',
    kind: 'project_fact',
    source_class: 'agent_handoff',
    project_id: 'proj-handoff-sec',
    scope_id: 'scope-9',
    observed_at: '2026-11-26T00:00:00Z',
    payload_hash: 'hash-701',
    provenance: [{ type: 'agent', ref: 'handoff-card-01', content_hash: 'ph-1' }],
    claim: JSON.stringify(handoffPayload(overrides))
  };
}

const STATUS = { configured: true, source: 'canonical_ledger' };

function snapshotOf(records) {
  return { schema: 'onoes-mind-recall/v1', source: 'canonical_ledger', observedAt: '2026-11-26T01:00:00Z', requestId: 'req-1', records };
}

function setup(records) {
  const doc = makeDocument();
  const root = new FakeElement('div');
  const calls = [];
  const request = async (path, options) => {
    calls.push({ path, options });
    if (path === '/api/mind/status') return STATUS;
    if (path === '/api/mind/recall') return snapshotOf(records);
    throw Error('unexpected request ' + path);
  };
  const view = createMindRecallView({ root, request, doc });
  const section = root.children[0];
  const [check, query, read, clear] = section.children.filter(n => n.tag === 'button' || n.tag === 'input');
  return { view, root, section, check, query, read, clear, calls };
}

async function readCard(harness, record) {
  harness.view.setAvailable(true);
  harness.check.dispatch('click');
  await new Promise(resolve => setImmediate(resolve));
  harness.query.value = 'handoff query';
  harness.query.dispatch('input');
  harness.read.dispatch('click');
  await new Promise(resolve => setImmediate(resolve));
  const results = harness.section.children[harness.section.children.length - 1];
  const note = results.children[0];
  assert.match(note.textContent, /^Source: Onoes-Mind canonical ledger/);
  return { results, card: results.children[results.children.length - 1] };
}

test('valid decisions and lessons render collapsed details before Completed', async () => {
  const record = handoffRecord({
    decisions: ['Adopt collapsed cards', 'Keep text-only bodies with\nliteral <script>alert(1)</script> and <img src=x onerror=1> text'],
    lessons: ['A lesson with a newline\nand a second line'],
    completed: ['Built the card'],
    remaining: ['Ship it']
  });
  const harness = setup([record]);
  const { card } = await readCard(harness, record);
  const details = detailsNodes(card).filter(d => summaryLabels(d).some(s => s === 'Decisions (reported)' || s === 'Lessons learned (reported)'));
  assert.equal(details.length, 2);
  assert.equal(summaryLabels(details[0])[0], 'Decisions (reported)');
  assert.equal(summaryLabels(details[1])[0], 'Lessons learned (reported)');
  for (const box of details) assert.notEqual(box.open, true);
  const flat = collect(card);
  const decIndex = flat.indexOf(details[0]);
  const lessonIndex = flat.indexOf(details[1]);
  assert.notEqual(decIndex, lessonIndex);
  const completedLabelIndex = flat.findIndex(n => n.tag === 'strong' && n.textContent === 'Completed (reported)');
  assert.ok(completedLabelIndex >= 0);
  assert.ok(decIndex < completedLabelIndex);
  assert.ok(lessonIndex < completedLabelIndex);
  const bodies = collect(details[0]).filter(n => n.tag === 'p');
  assert.equal(bodies[1].textContent, 'Keep text-only bodies with\nliteral <script>alert(1)</script> and <img src=x onerror=1> text');
  assert.equal(bodies[1].style.whiteSpace, 'pre-wrap');
  assert.equal(collect(details[1]).filter(n => n.tag === 'p')[0].textContent, 'A lesson with a newline\nand a second line');
  assert.equal(collect(card).filter(n => n.tag === 'a').length, 0);
  assert.equal(collect(card).filter(n => n.tag === 'script' || n.tag === 'img').length, 0);
  assert.ok(texts(card).includes('Project handoff'));
  assert.ok(texts(card).some(t => t.includes('recorded author worker_alpha') && t.includes('Document revision 3')));
  assert.ok(texts(card).some(t => t === 'Verify the readable card'));
  assert.ok(texts(card).includes('Completed (reported)'));
  assert.ok(texts(card).includes('Built the card'));
  assert.ok(texts(card).includes('Remaining work'));
  assert.ok(texts(card).includes('Ship it'));
  const source = detailsNodes(card).find(d => summaryLabels(d)[0] === 'Source details');
  assert.ok(source);
  assert.equal(source.children.at(-1).textContent, record.claim);
  assert.ok(texts(source).some(t => t.includes('agent: handoff-card-01 · ph-1')));
  assert.deepEqual(harness.calls.map(c => c.path), ['/api/mind/status', '/api/mind/recall']);
});

test('absent decisions/lessons remain valid and add no new sections', async () => {
  const record = handoffRecord({ completed: ['Done thing'] });
  const harness = setup([record]);
  const { card } = await readCard(harness, record);
  assert.deepEqual(summaryLabels(card).filter(s => s !== 'Source details'), []);
  assert.equal(detailsNodes(card).length, 1);
  assert.ok(texts(card).includes('Completed (reported)'));
  assert.equal(card.children[0].tag, 'h3');
  assert.equal(card.children[0].textContent, 'Project handoff');
});

test('empty decisions and lessons arrays each show None recorded', async () => {
  const record = handoffRecord({ decisions: [], lessons: [] });
  const harness = setup([record]);
  const { card } = await readCard(harness, record);
  const boxes = detailsNodes(card).filter(d => summaryLabels(d).some(s => s === 'Decisions (reported)' || s === 'Lessons learned (reported)'));
  assert.equal(boxes.length, 2);
  for (const box of boxes) {
    const ps = collect(box).filter(n => n.tag === 'p');
    assert.equal(ps.length, 1);
    assert.equal(ps[0].textContent, 'None recorded.');
  }
});

test('each invalid decisions or lessons shape falls back to the exact plain-text claim', async () => {
  const long = 'x'.repeat(4097);
  const invalidOverridesList = [
    { decisions: 'not-an-array' },
    { lessons: 'not-an-array' },
    { decisions: ['ok', 7] },
    { lessons: ['ok', {}] },
    { decisions: Array.from({ length: 33 }, (_, i) => 'item ' + i) },
    { lessons: Array.from({ length: 33 }, (_, i) => 'item ' + i) },
    { decisions: [long] },
    { lessons: [long] }
  ];
  for (const overrides of invalidOverridesList) {
    const record = handoffRecord(overrides);
    const harness = setup([record]);
    const { card } = await readCard(harness, record);
    assert.equal(card.children[0].tag, 'p');
    assert.equal(card.children[0].textContent, record.claim);
    assert.equal(collect(card).filter(n => n.tag === 'h3').length, 0);
    assert.deepEqual(summaryLabels(card).filter(s => s !== 'Source details'), []);
    assert.deepEqual(harness.calls.map(c => c.path), ['/api/mind/status', '/api/mind/recall']);
  }
});

test('wrong project or source class cannot get structured sections', async () => {
  const wrongProject = handoffRecord({ decisions: ['d'], lessons: ['l'] });
  wrongProject.project_id = 'proj-other';
  const wrongClass = handoffRecord({ decisions: ['d'], lessons: ['l'] });
  wrongClass.source_class = 'plain_note';
  for (const record of [wrongProject, wrongClass]) {
    const harness = setup([record]);
    const { card } = await readCard(harness, record);
    assert.equal(card.children[0].tag, 'p');
    assert.equal(card.children[0].textContent, record.claim);
    assert.deepEqual(summaryLabels(card).filter(s => s !== 'Source details'), []);
  }
});

test('access loss and clear remove sections with no write or automatic read', async () => {
  const record = handoffRecord({ decisions: ['Keep it collapsed'], lessons: ['Card first'] });
  const harness = setup([record]);
  const { results } = await readCard(harness, record);
  assert.equal(detailsNodes(results).filter(d => summaryLabels(d).includes('Decisions (reported)')).length, 1);
  assert.deepEqual(harness.calls.map(c => c.path), ['/api/mind/status', '/api/mind/recall']);
  harness.view.setAvailable(false);
  assert.equal(results.children.length, 0);
  harness.query.value = 'handoff query';
  harness.read.dispatch('click');
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(results.children.length, 0);
  harness.view.setAvailable(true);
  harness.check.dispatch('click');
  await new Promise(resolve => setImmediate(resolve));
  harness.query.value = 'handoff query';
  harness.query.dispatch('input');
  harness.read.dispatch('click');
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(detailsNodes(results).filter(d => summaryLabels(d).includes('Decisions (reported)')).length, 1);
  harness.clear.dispatch('click');
  assert.equal(results.children.length, 0);
  for (const call of harness.calls) {
    assert.ok(call.path === '/api/mind/status' || call.path === '/api/mind/recall');
    if (call.path === '/api/mind/recall') assert.equal(call.options.method, 'POST');
  }
});

test('existing memory input type and search guards remain unchanged', () => {
  const harness = setup([]);
  assert.equal(harness.query.attributes.get('type'), 'search');
  assert.equal(harness.query.maxLength, 512);
  assert.equal(harness.read.disabled, true);
  harness.view.setAvailable(true);
  assert.equal(harness.read.disabled, true);
  harness.check.dispatch('click');
  harness.read.dispatch('click');
  return Promise.resolve().then(() => {
    assert.deepEqual(harness.calls.map(c => c.path), ['/api/mind/status']);
    harness.query.value = '   ';
    harness.query.dispatch('input');
    assert.equal(harness.read.disabled, true);
    harness.query.value = 'real query';
    harness.query.dispatch('input');
    assert.equal(harness.read.disabled, false);
    harness.query.dispatch('keydown', { key: 'Enter', isComposing: false, repeat: false, preventDefault() {} });
    return new Promise(resolve => setImmediate(resolve));
  }).then(() => {
    assert.deepEqual(harness.calls.map(c => c.path), ['/api/mind/status', '/api/mind/recall']);
  });
});
