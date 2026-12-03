import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, realpath, rm } from 'node:fs/promises';
import path from 'node:path';

const CATALOG_SCHEMA = 'onoes-mind-handoff-catalog/v1';

async function cleanupTempDir(dataDir) {
  const actual = await realpath(dataDir);
  const parent = await realpath(path.join(process.cwd(), 'test'));
  assert.equal(path.dirname(actual), parent, 'refusing to delete a path outside the real temp parent');
  assert.match(path.basename(actual), /^app03-handoff-(catalog|disabled)-/, 'refusing to delete a path outside our tempdir prefix');
  await rm(actual, { recursive: true, force: true, maxRetries: 3 });
}

function approvedFixture() {
  return {
    baseUrl: 'http://127.0.0.1:12345/',
    token: 'synthetic-native-token',
    binding: {
      servicePrincipal: 'mesh-recall',
      storeId: '00000000-0000-4000-8000-000000000001',
      environment: 'synthetic',
      scopeId: 'project/onoes-mind/shared',
      reviewRef: 'fixture:review-only-not-live-approval',
    },
  };
}

const catalogRecord = (recordId, scope = 'project/onoes-mind/shared') => ({
  record_id: recordId,
  scope_id: scope,
  kind: 'project_fact',
  project_id: 'fixture',
  payload_hash: 'a'.repeat(64),
  revision_id: 3,
  claim: 'fixture handoff claim for ' + recordId,
  source_class: 'agent_handoff',
  observed_at: null,
  provenance: [{ type: 'fixture', ref: 'fixture:handoff', content_hash: 'b'.repeat(64) }],
});

const catalogBody = (records, nextCursor = null) => ({
  schema: CATALOG_SCHEMA,
  requestId: 'fixture-request',
  source: 'canonical_ledger',
  observedAt: new Date().toISOString(),
  records,
  next_cursor: nextCursor,
});

async function withNativeApp(run) {
  const { startApp } = await import('../server.mjs');
  const http = await import('node:http');
  const names = ['MESH_STANDALONE', 'MESH_RELAY', 'MESH_RELAY_MODE', 'MESH_MODEL_OBSERVATION', 'MESH_NEMOTRON_CONTROL', 'MESH_SIMPLE_FLOW', 'MESH_NIMS'];
  const old = Object.fromEntries(names.map(name => [name, process.env[name]]));
  delete process.env.MESH_STANDALONE;
  delete process.env.MESH_RELAY;
  process.env.MESH_RELAY_MODE = 'child';
  for (const name of names.slice(3)) process.env[name] = '0';
  const state = { calls: 0, scope: 'project/onoes-mind/shared', release: null, recordsOverride: null, upstreamStatus: 200, upstreamBody: null };
  let markArrived = () => {};
  state.arrived = new Promise(resolve => { markArrived = resolve; });
  const reader = http.createServer((req, res) => {
    state.calls++;
    assert.equal(req.url, '/v1/handoffs');
    assert.equal(req.headers.authorization, 'Bearer synthetic-native-token');
    let raw = '';
    req.on('data', chunk => { raw += chunk; });
    req.on('end', async () => {
      state.lastWire = JSON.parse(raw);
      markArrived();
      if (state.release) await state.release;
      const payload = state.upstreamBody ?? JSON.stringify(
        catalogBody(state.recordsOverride ?? [catalogRecord('fixture-record-1', state.scope), catalogRecord('fixture-record-2', state.scope)], 'fixture-record-2')
      );
      res.writeHead(state.upstreamStatus, { 'Content-Type': 'application/json' });
      res.end(payload);
    });
  });
  const dataDir = await mkdtemp(path.join(process.cwd(), 'test', 'app03-handoff-catalog-'));
  let app;
  try {
    await new Promise((resolve, reject) => { reader.once('error', reject); reader.listen(0, '127.0.0.1', resolve); });
    const options = approvedFixture();
    options.baseUrl = 'http://127.0.0.1:' + reader.address().port + '/';
    app = await startApp({ dataDir: path.relative(process.cwd(), dataDir), relayEnabled: false, mindRecallOptions: options });
    const boot = await fetch(app.url + '/api/trial-session/bootstrap', { method: 'POST', headers: { Origin: app.url, 'Content-Type': 'application/json' }, body: '{}' });
    const session = boot.headers.get('set-cookie').split(';')[0];
    const page = await boot.json();
    state.url = app.url;
    state.headers = { Origin: app.url, 'Content-Type': 'application/json', Cookie: session, 'X-Trial-CSRF': page.csrfToken };
    state.catalog = (body, method = 'POST', headers = state.headers) =>
      fetch(app.url + '/api/mind/handoffs', { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
    await run(state);
  } finally {
    await app?.close();
    reader.closeAllConnections();
    await new Promise(resolve => reader.close(resolve));
    for (const name of names) { if (old[name] === undefined) delete process.env[name]; else process.env[name] = old[name]; }
    await cleanupTempDir(dataDir);
  }
}

test('admitted handoff catalog read returns the verified page and unchanged cursor over the exact fixed wire', async () => {
  await withNativeApp(async s => {
    const response = await s.catalog({ limit: 5, after: 'fixture-record-0' });
    assert.equal(response.status, 200);
    const page = await response.json();
    assert.equal(page.schema, CATALOG_SCHEMA);
    assert.deepEqual(page.records.map(r => r.record_id), ['fixture-record-1', 'fixture-record-2']);
    assert.equal(page.records[0].revision_id, 3);
    assert.deepEqual(page.records[0].provenance, [{ type: 'fixture', ref: 'fixture:handoff', content_hash: 'b'.repeat(64) }]);
    assert.equal(page.next_cursor, 'fixture-record-2');
    assert.equal(s.calls, 1);
    assert.deepEqual(s.lastWire, { schema: CATALOG_SCHEMA, limit: 5, after: 'fixture-record-0' });
    assert.deepEqual(Object.keys(s.lastWire).sort(), ['after', 'limit', 'schema']);
    assert.doesNotMatch(JSON.stringify(page), /synthetic-native-token|storeId|reviewRef|servicePrincipal|00000000-0000-4000-8000-000000000001/);
  });
});

test('unauthenticated, wrong-origin and missing-CSRF callers are refused with zero upstream requests', async () => {
  await withNativeApp(async s => {
    assert.equal((await fetch(s.url + '/api/mind/handoffs', { method: 'POST', headers: { 'Content-Type': 'application/json', Origin: s.url, 'X-Trial-CSRF': s.headers['X-Trial-CSRF'] }, body: JSON.stringify({ limit: 5, after: null }) })).status, 401);
    assert.equal((await fetch(s.url + '/api/mind/handoffs', { method: 'POST', headers: { ...s.headers, Origin: 'http://127.0.0.1:1' }, body: JSON.stringify({ limit: 5, after: null }) })).status, 403);
    const noCsrf = { ...s.headers }; delete noCsrf['X-Trial-CSRF'];
    const missing = await fetch(s.url + '/api/mind/handoffs', { method: 'POST', headers: noCsrf, body: JSON.stringify({ limit: 5, after: null }) });
    assert.ok([401, 403].includes(missing.status));
    assert.equal(s.calls, 0);
  });
});

test('disconnected Mind reader answers 503 for an admitted handoff catalog request', async () => {
  const { startApp } = await import('../server.mjs');
  const names = ['MESH_STANDALONE', 'MESH_RELAY', 'MESH_RELAY_MODE', 'MESH_MODEL_OBSERVATION', 'MESH_NEMOTRON_CONTROL', 'MESH_SIMPLE_FLOW', 'MESH_NIMS'];
  const old = Object.fromEntries(names.map(name => [name, process.env[name]]));
  delete process.env.MESH_STANDALONE;
  delete process.env.MESH_RELAY;
  process.env.MESH_RELAY_MODE = 'child';
  for (const name of names.slice(3)) process.env[name] = '0';
  const dataDir = await mkdtemp(path.join(process.cwd(), 'test', 'app03-handoff-disabled-'));
  let app;
  try {
    app = await startApp({ dataDir: path.relative(process.cwd(), dataDir), relayEnabled: false });
    const boot = await fetch(app.url + '/api/trial-session/bootstrap', { method: 'POST', headers: { Origin: app.url, 'Content-Type': 'application/json' }, body: '{}' });
    const page = await boot.json();
    const headers = { Origin: app.url, 'Content-Type': 'application/json', Cookie: boot.headers.get('set-cookie').split(';')[0], 'X-Trial-CSRF': page.csrfToken };
    assert.equal((await fetch(app.url + '/api/mind/handoffs', { method: 'POST', headers, body: JSON.stringify({ limit: 5, after: null }) })).status, 503);
  } finally {
    await app?.close();
    for (const name of names) { if (old[name] === undefined) delete process.env[name]; else process.env[name] = old[name]; }
    await cleanupTempDir(dataDir);
  }
});

test('valid admission with wrong method is 405 and invalid input is 400 before any upstream request', async () => {
  await withNativeApp(async s => {
    assert.equal((await s.catalog(undefined, 'GET')).status, 405);
    assert.equal((await s.catalog({}, 'DELETE')).status, 405);
    for (const body of [
      { limit: 5, after: null, query: 'extra' },
      { limit: 5, after: null, scope: 'project/onoes-mind/shared' },
      { limit: 5, after: null, token: 'caller-token' },
      { limit: 5, after: null, baseUrl: 'http://127.0.0.1:9/' },
      { limit: true, after: null },
      { limit: 0, after: null },
      { limit: 21, after: null },
      { limit: 5, after: 'cursor\n' },
      { limit: 5, after: 'bad cursor' },
      { limit: 5 },
    ]) assert.equal((await s.catalog(body)).status, 400, JSON.stringify(body));
    assert.equal(s.calls, 0);
  });
});

test('malformed, private-scope or failing upstream catalogs produce a sanitized 503 with no private content', async () => {
  await withNativeApp(async s => {
    s.recordsOverride = [{ claim: 'malformed handoff record' }];
    let response = await s.catalog({ limit: 5, after: null });
    assert.equal(response.status, 503);
    assert.doesNotMatch(await response.text(), /malformed handoff record|synthetic-native-token/);
    s.recordsOverride = [catalogRecord('fixture-record-1', 'agent/echo/private')];
    response = await s.catalog({ limit: 5, after: null });
    assert.equal(response.status, 503);
    assert.doesNotMatch(await response.text(), /agent\/echo|fixture handoff claim|synthetic-native-token/);
    s.recordsOverride = null;
    s.upstreamStatus = 500;
    s.upstreamBody = 'upstream private failure detail';
    response = await s.catalog({ limit: 5, after: null });
    assert.equal(response.status, 503);
    assert.doesNotMatch(await response.text(), /upstream private failure detail|synthetic-native-token/);
    assert.equal(s.calls, 3);
  });
});

test('an upstream reply that lands after session logout must not return the private payload', async () => {
  await withNativeApp(async s => {
    let releaseUpstream;
    s.release = new Promise(resolve => { releaseUpstream = resolve; });
    const pending = s.catalog({ limit: 5, after: null }).catch(error => ({ status: 0, text: async () => String(error?.message ?? ''), transportFailure: true }));
    let arrivalTimer;
    try {
      await Promise.race([
        s.arrived,
        new Promise((_, reject) => { arrivalTimer = setTimeout(() => reject(new Error('upstream request never arrived within 5000ms')), 5000); }),
      ]);
    } finally {
      clearTimeout(arrivalTimer);
    }
    const loggedOut = await fetch(s.url + '/api/trial-session/logout', { method: 'POST', headers: s.headers, body: '{}' });
    assert.equal(loggedOut.status, 204);
    releaseUpstream();
    const response = await pending;
    assert.ok(response.transportFailure || response.status !== 200);
    // The route may answer 401/403, or an empty-body connection close that fetch reports as a network error.
    const body = await response.text().catch(() => '');
    assert.doesNotMatch(body, /fixture handoff claim|synthetic-native-token/);
    assert.equal(s.calls, 1);
  });
});
