// Real loopback HTTP coverage for GET /api/relay/local-worker (APP03 only).
// Drives the actual startApp from ../server.mjs against a disposable
// test/app03-* database. No external hosts, no model/chat/send/dispatch calls.
import test from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { startApp } from '../server.mjs';

const SCOPED_ENV = {
  MESH_STANDALONE: '0',
  MESH_RELAY_MODE: 'child',
  MESH_NEMOTRON_CONTROL: '0',
  MESH_MODEL_OBSERVATION: '0',
};

function useScopedEnv(t) {
  const saved = {};
  for (const key of Object.keys(SCOPED_ENV)) {
    saved[key] = process.env[key];
    process.env[key] = SCOPED_ENV[key];
  }
  t.after(() => {
    for (const key of Object.keys(SCOPED_ENV)) {
      if (saved[key] === undefined) delete process.env[key];
      else process.env[key] = saved[key];
    }
  });
}

function freshDataDir(name) {
  return `test/app03-${name}-${randomUUID()}`;
}

// Session admission for this app only: bootstrap returns the CSRF token and a
// Set-Cookie whose first portion becomes the Cookie header.
async function admit(url) {
  const res = await fetch(`${url}/api/trial-session/bootstrap`, {
    method: 'POST',
    headers: { Origin: url, 'Content-Type': 'application/json' },
    body: '{}',
  });
  assert.equal(res.status, 201);
  const body = await res.json();
  assert.equal(typeof body.csrfToken, 'string');
  const setCookie = res.headers.get('set-cookie');
  assert.ok(setCookie);
  const cookie = setCookie.split(';')[0];
  return {
    Origin: url,
    'Content-Type': 'application/json',
    Cookie: cookie,
    'X-Trial-CSRF': body.csrfToken,
  };
}

const TERMINAL_FIXTURE = {
  schema: 'onoes-local-worker-observation/v1',
  taskId: 'worker-http-fixture',
  recordedStatus: 'READY_FOR_REVIEW',
  workerLiveness: 'UNKNOWN',
  retryAuthorized: false,
  automaticApply: false,
  functionalTestsVerified: false,
  leasePresent: false,
  modelTasks: 1,
  changedFiles: ['package.json'],
  checks: 'STATIC_AND_CONTENT_ONLY',
};

const UNCONFIGURED_PROJECTION = {
  schema: 'onoes-relay-local-worker/v1',
  configured: false,
  available: false,
  workerLiveness: 'UNKNOWN',
  retryAuthorized: false,
  automaticApply: false,
  functionalTestsVerified: false,
};

const SANITIZED_UNAVAILABLE = {
  schema: 'onoes-relay-local-worker/v1',
  configured: true,
  available: false,
  workerLiveness: 'UNKNOWN',
  retryAuthorized: false,
  automaticApply: false,
  functionalTestsVerified: false,
};

test('default authenticated GET returns the unconfigured projection with zero callback calls', async t => {
  useScopedEnv(t);
  const app = await startApp({
    port: 0,
    dataDir: freshDataDir('worker-http-default'),
    relayEnabled: false,
    nodeProbeTestOptions: { spawnImpl: () => { throw Error('No native probe'); } },
  });
  try {
    const headers = await admit(app.url);
    const res = await fetch(`${app.url}/api/relay/local-worker`, { headers });
    assert.equal(res.status, 200);
    assert.equal(res.headers.get('cache-control'), 'no-store');
    assert.deepEqual(await res.json(), UNCONFIGURED_PROJECTION);
  } finally { await app.close(); }
});

test('unadmitted GET is 401 and a wrong Origin is 403 without invoking the callback', async t => {
  useScopedEnv(t);
  let calls = 0;
  const app = await startApp({
    port: 0,
    dataDir: freshDataDir('worker-http-guard'),
    relayEnabled: false,
    nodeProbeTestOptions: { spawnImpl: () => { throw Error('No native probe'); } },
    localWorkerObservationOptions: { observe: () => { calls += 1; return TERMINAL_FIXTURE; } },
  });
  try {
    const unadmitted = await fetch(`${app.url}/api/relay/local-worker`);
    assert.equal(unadmitted.status, 401);
    const headers = await admit(app.url);
    const wrongOrigin = await fetch(`${app.url}/api/relay/local-worker`, {
      headers: { ...headers, Origin: 'http://127.0.0.1:1' },
    });
    assert.equal(wrongOrigin.status, 403);
    assert.equal(calls, 0);
  } finally { await app.close(); }
});

test('admitted GET returns the terminal READY_FOR_REVIEW projection with no secret extras', async t => {
  useScopedEnv(t);
  let calls = 0;
  const app = await startApp({
    port: 0,
    dataDir: freshDataDir('worker-http-terminal'),
    relayEnabled: false,
    nodeProbeTestOptions: { spawnImpl: () => { throw Error('No native probe'); } },
    localWorkerObservationOptions: {
      observe: () => {
        calls += 1;
        return {
          ...TERMINAL_FIXTURE,
          instruction: 'NEVER-SURFACE-INSTRUCTION',
          reason: 'NEVER-SURFACE-REASON',
          stdout: 'NEVER-SURFACE-STDOUT',
          runtimePath: 'C:/private/NEVER-SURFACE-RUNTIME',
        };
      },
    },
  });
  try {
    const headers = await admit(app.url);
    const res = await fetch(`${app.url}/api/relay/local-worker`, { headers });
    assert.equal(res.status, 200);
    assert.equal(res.headers.get('cache-control'), 'no-store');
    const body = await res.json();
    assert.equal(body.schema, 'onoes-relay-local-worker/v1');
    assert.equal(body.configured, true);
    assert.equal(body.available, true);
    assert.equal(body.source, 'local_worker_record');
    assert.equal(body.taskId, 'worker-http-fixture');
    assert.equal(body.recordedStatus, 'READY_FOR_REVIEW');
    assert.equal(body.modelTasks, 1);
    assert.deepEqual(body.changedFiles, ['package.json']);
    assert.equal(body.checks, 'STATIC_AND_CONTENT_ONLY');
    assert.equal(body.workerLiveness, 'UNKNOWN');
    assert.equal(body.retryAuthorized, false);
    assert.equal(body.automaticApply, false);
    assert.equal(body.functionalTestsVerified, false);
    assert.equal(body.leasePresent, false);
    const text = JSON.stringify(body);
    for (const secret of ['NEVER-SURFACE-INSTRUCTION', 'NEVER-SURFACE-REASON', 'NEVER-SURFACE-STDOUT', 'NEVER-SURFACE-RUNTIME', 'runtimePath', 'instruction', 'reason', 'stdout']) {
      assert.ok(!text.includes(secret), `response must not contain ${secret}`);
    }
    assert.equal(calls, 1);
  } finally { await app.close(); }
});

test('POST, PUT and DELETE on the worker route are 405 and invoke no callback', async t => {
  useScopedEnv(t);
  let calls = 0;
  const app = await startApp({
    port: 0,
    dataDir: freshDataDir('worker-http-methods'),
    relayEnabled: false,
    nodeProbeTestOptions: { spawnImpl: () => { throw Error('No native probe'); } },
    localWorkerObservationOptions: { observe: () => { calls += 1; return TERMINAL_FIXTURE; } },
  });
  try {
    const headers = await admit(app.url);
    for (const method of ['POST', 'PUT', 'DELETE']) {
      const res = await fetch(`${app.url}/api/relay/local-worker`, { method, headers, body: '{}' });
      assert.equal(res.status, 405, `${method} must be 405`);
    }
    assert.equal(calls, 0);
  } finally { await app.close(); }
});

test('a query path cannot configure or select the observer and invokes no callback', async t => {
  useScopedEnv(t);
  let calls = 0;
  const app = await startApp({
    port: 0,
    dataDir: freshDataDir('worker-http-query'),
    relayEnabled: false,
    nodeProbeTestOptions: { spawnImpl: () => { throw Error('No native probe'); } },
    localWorkerObservationOptions: { observe: () => { calls += 1; return TERMINAL_FIXTURE; } },
  });
  try {
    const headers = await admit(app.url);
    for (const path of [
      '/api/relay/local-worker?runtimePath=C:/private/worker.json',
      '/api/relay/local-worker/unknown-subpath',
    ]) {
      const res = await fetch(`${app.url}${path}`, { headers });
      assert.ok(res.status === 400 || res.status === 404, `${path} must be 400 or 404, got ${res.status}`);
    }
    assert.equal(calls, 0);
  } finally { await app.close(); }
});

test('invalid or unknown observation options are rejected with a generic Error', async t => {
  useScopedEnv(t);
  const base = {
    port: 0,
    relayEnabled: false,
    nodeProbeTestOptions: { spawnImpl: () => { throw Error('No native probe'); } },
  };
  for (const bad of [
    null,
    [],
    'not-an-options-object',
    7,
    true,
    () => {},
    { observe: () => TERMINAL_FIXTURE, runtimePath: 'C:/private/worker.json' },
    { observe: 'not-a-function' },
    { timeoutMs: 0 },
  ]) {
    await assert.rejects(
      () => startApp({ ...base, dataDir: freshDataDir('worker-http-badopt'), localWorkerObservationOptions: bad }),
      err => err instanceof Error && !(err.name === 'TaskError'),
    );
  }
});

test('standalone ignores a valid callback: configured:false and never invoked', async t => {
  const saved = {};
  for (const key of Object.keys(SCOPED_ENV)) {
    saved[key] = process.env[key];
    process.env[key] = SCOPED_ENV[key];
  }
  process.env.MESH_STANDALONE = '1';
  let calls = 0;
  const app = await startApp({
    port: 0,
    dataDir: freshDataDir('worker-http-standalone'),
    relayEnabled: false,
    localWorkerObservationOptions: { observe: () => { calls += 1; return TERMINAL_FIXTURE; } },
  });
  try {
    const headers = await admit(app.url);
    const res = await fetch(`${app.url}/api/relay/local-worker`, { headers });
    assert.equal(res.status, 200);
    assert.deepEqual(await res.json(), UNCONFIGURED_PROJECTION);
    assert.equal(calls, 0);
  } finally {
    await app.close();
    for (const key of Object.keys(SCOPED_ENV)) {
      if (saved[key] === undefined) delete process.env[key];
      else process.env[key] = saved[key];
    }
  }
});

test('a malformed DTO and a throwing callback return the sanitized unavailable shape', async t => {
  useScopedEnv(t);
  const cases = [
    { label: 'malformed-dto', observe: () => ({ schema: 'onoes-local-worker-observation/v1', taskId: 'bad!!' }) },
    { label: 'sync-throw', observe: () => { throw Error('PRIVATE-CALLBACK-FAILURE'); } },
  ];
  for (const item of cases) {
    const app = await startApp({
      port: 0,
      dataDir: freshDataDir(`worker-http-${item.label}`),
      relayEnabled: false,
      nodeProbeTestOptions: { spawnImpl: () => { throw Error('No native probe'); } },
      localWorkerObservationOptions: { observe: item.observe },
    });
    try {
      const headers = await admit(app.url);
      const res = await fetch(`${app.url}/api/relay/local-worker`, { headers });
      assert.equal(res.status, 200);
      const body = await res.json();
      assert.deepEqual(body, SANITIZED_UNAVAILABLE);
      assert.ok(!JSON.stringify(body).includes('PRIVATE-CALLBACK-FAILURE'));
    } finally { await app.close(); }
  }
});

test('an abort-ignoring hanging callback times out bounded, then a fresh GET succeeds', async t => {
  useScopedEnv(t);
  let calls = 0;
  let signalObserved = null;
  let release = null;
  const app = await startApp({
    port: 0,
    dataDir: freshDataDir('worker-http-timeout'),
    relayEnabled: false,
    nodeProbeTestOptions: { spawnImpl: () => { throw Error('No native probe'); } },
    localWorkerObservationOptions: {
      timeoutMs: 15,
      observe: ({ signal }) => {
        calls += 1;
        signalObserved = signal;
        if (calls === 1) {
          return new Promise(resolve => {
            release = () => resolve(TERMINAL_FIXTURE);
            // The callback ignores abort; only the reader-side timeout can settle it.
            const hold = setTimeout(() => resolve(TERMINAL_FIXTURE), 5000);
            hold.unref?.();
          });
        }
        return TERMINAL_FIXTURE;
      },
    },
  });
  try {
    const headers = await admit(app.url);
    const started = Date.now();
    const first = await fetch(`${app.url}/api/relay/local-worker`, { headers });
    const elapsed = Date.now() - started;
    assert.equal(first.status, 200);
    assert.deepEqual(await first.json(), SANITIZED_UNAVAILABLE);
    assert.ok(elapsed < 5000, `timed-out read must settle quickly, took ${elapsed}ms`);
    assert.equal(calls, 1);
    assert.ok(signalObserved && signalObserved.aborted, 'the read signal must be aborted after the timeout');
    release();
    const second = await fetch(`${app.url}/api/relay/local-worker`, { headers });
    assert.equal(second.status, 200);
    const body = await second.json();
    assert.equal(body.configured, true);
    assert.equal(body.available, true);
    assert.equal(body.taskId, 'worker-http-fixture');
    assert.equal(calls, 2);
  } finally { await app.close(); }
});

test('session logout during a pending read yields 401 with no projection and one callback call', async t => {
  useScopedEnv(t);
  let calls = 0;
  let release = null;
  const app = await startApp({
    port: 0,
    dataDir: freshDataDir('worker-http-sessionloss'),
    relayEnabled: false,
    nodeProbeTestOptions: { spawnImpl: () => { throw Error('No native probe'); } },
    localWorkerObservationOptions: {
      observe: () => {
        calls += 1;
        return new Promise(resolve => { release = () => resolve(TERMINAL_FIXTURE); });
      },
    },
  });
  try {
    const headers = await admit(app.url);
    const pending = fetch(`${app.url}/api/relay/local-worker`, { headers });
    pending.catch(() => {}); // Keep cleanup failures from becoming an unhandled rejection; awaiting pending still fails the test.
    for (let waited = 0; calls === 0 && waited < 2000; waited += 20) {
      await new Promise(resolve => setTimeout(resolve, 20));
    }
    assert.equal(calls, 1, 'the callback must have started before the logout');
    const logout = await fetch(`${app.url}/api/trial-session/logout`, { method: 'POST', headers, body: '{}' });
    assert.ok(logout.status === 200 || logout.status === 204, `logout must be accepted, got ${logout.status}`);
    release();
    const res = await pending;
    assert.equal(res.status, 401);
    const text = await res.text();
    assert.ok(!text.includes('worker-http-fixture'), 'no task projection may leak after session loss');
    assert.ok(!text.includes('READY_FOR_REVIEW'), 'no worker projection may leak after session loss');
    assert.equal(calls, 1);
  } finally { release?.(); await app.close(); }
});
