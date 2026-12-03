// Real-source tests for transport-read isolation in public/app.js.
// Extracts the ACTUAL api()/verifyMeshHealthForRead slice (from
// `let readHealthFlight = null;` up to `function selectTask(`), appends
// globalThis.testApi = api, and runs it in an isolated node:vm context with
// synthetic fixtures only. No real network.
import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import fs from 'node:fs';

const source = fs.readFileSync(new URL('../public/app.js', import.meta.url), 'utf8');
const START = 'let readHealthFlight = null;';
const END = 'function selectTask(';
const start = source.indexOf(START);
const end = source.indexOf(END);
assert.ok(start >= 0 && end > start, 'actual api() slice markers must exist in public/app.js');
const slice = source.slice(start, end) + '\nglobalThis.testApi = api;\n';

// Faithful Response fixtures: the real Response when the host exposes it,
// otherwise a minimal fixture with the same observable shape.
const RealResponse = typeof globalThis.Response === 'function' ? globalThis.Response : null;
function jsonResponse(body, status = 200) {
  const text = JSON.stringify(body);
  if (RealResponse) return new RealResponse(text, { status });
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: () => null },
    text: async () => text,
  };
}

function textResponse(text, status = 200) {
  if (RealResponse) return new RealResponse(text, { status });
  return { ok: status >= 200 && status < 300, status, headers: { get: () => null }, text: async () => text };
}

function createHarness(fetchImpl) {
  const state = {
    admitted: true,
    demo: { csrfToken: 'synthetic-csrf', expiresAt: Date.now() + 600000 },
    generation: 1,
    lifecycleSuspended: false,
    workspaceLocked: false,
    clears: 0,
    clearReasons: [],
    controlsCalls: 0,
    fetchCalls: [],
  };
  const sandbox = {
    console,
    setTimeout,
    clearTimeout,
    AbortController,
    Promise,
    Error,
    TypeError,
    JSON,
    Date,
    Math,
    setImmediate,
    String,
    Number,
    Array,
    Object,
    RegExp,
    Boolean,
    navigator: { onLine: true },
    controls: () => { state.controlsCalls += 1; },
    fetch: (route, options) => {
      state.fetchCalls.push({ route, method: options?.method ?? 'GET' });
      return fetchImpl(route, options, state);
    },
  };
  // The five state variables live in `state`, not as sandbox globals. Expose
  // them as getter/setter pairs BEFORE vm.runInContext so the actual slice
  // reads and writes the live harness state.
  for (const key of ['admitted', 'demo', 'generation', 'lifecycleSuspended', 'workspaceLocked']) {
    Object.defineProperty(sandbox, key, {
      get: () => state[key],
      set: value => { state[key] = value; },
      enumerable: true,
      configurable: false,
    });
  }
  // Model production proofAvailable(): it CLEARS and returns false when the
  // page is hidden or offline; returns false WITHOUT clearing when the proof
  // is missing; expiry clears as in production. It does not consult admitted/workspaceLocked.
  sandbox.proofAvailable = () => {
    if (state.lifecycleSuspended) { sandbox.clearPrivate('Page inactive. Start a fresh local task session when visible.'); return false; }
    if (!sandbox.navigator.onLine) { sandbox.clearPrivate('Offline. Private data cleared; reconnect and start a local task session.'); return false; }
    if (!state.demo) return false;
    if (Date.now() >= state.demo.expiresAt) {
      sandbox.clearPrivate(state.workspaceLocked
        ? 'Workspace locked. Choose Reconnect workspace to open saved tasks.'
        : 'Session expired. Reconnecting will reopen saved tasks.');
      return false;
    }
    return true;
  };
  // Model production currentDemo(): generation/object equality BEFORE calling proofAvailable.
  sandbox.currentDemo = (expectedDemo, expectedGeneration) =>
    expectedGeneration === state.generation && expectedDemo === state.demo && sandbox.proofAvailable();
  // Mirrors production clearPrivate: generation advances, proof and demo drop.
  sandbox.clearPrivate = reason => {
    state.clears += 1;
    state.clearReasons.push(reason);
    state.generation += 1;
    state.admitted = false;
    state.demo = undefined;
  };
  // The actual api() throws this class on 401/403.
  sandbox.SessionAuthorizationError = class SessionAuthorizationError extends Error {};
  vm.createContext(sandbox);
  vm.runInContext(slice, sandbox);
  return { api: sandbox.testApi, state, sandbox };
}

const HEALTH_OK = () => jsonResponse({ ok: true });

test('eligible read failure + fresh authenticated health 200 avoids clearPrivate', async () => {
  const { api, state } = createHarness((route, options) => {
    if (route === '/api/health') return Promise.resolve(HEALTH_OK());
    return Promise.reject(new TypeError('failed to fetch'));
  });
  await assert.rejects(
    () => api('/relay/api/agents/agent-1/sessions/session-9/messages?after=3'),
    err => /Read unavailable/.test(err.message),
  );
  assert.equal(state.clears, 0, 'healthy Mesh must not trigger global clearPrivate');
  assert.deepEqual(state.fetchCalls.map(c => c.route), ['/relay/api/agents/agent-1/sessions/session-9/messages?after=3', '/api/health']);
  assert.equal(state.fetchCalls.length, 2, 'exactly original + one health probe');
  assert.ok(state.demo, 'same demo retained');
  assert.equal(state.generation, 1, 'no expiry or session change');
});

test('abort-typed eligible failure also isolates; history POST eligible, never replayed', async () => {
  const { api, state } = createHarness((route, options) => {
    if (route === '/api/health') return Promise.resolve(HEALTH_OK());
    const err = new Error('The operation was aborted.');
    err.name = 'AbortError';
    return Promise.reject(err);
  });
  await assert.rejects(() => api('/api/relay/codex/history', { method: 'POST', body: JSON.stringify({ q: 'x' }) }), /Read unavailable/);
  assert.equal(state.clears, 0);
  assert.deepEqual(state.fetchCalls.map(c => [c.route, c.method]), [['/api/relay/codex/history', 'POST'], ['/api/health', 'GET']]);
});

test('health probe uses the same authenticated api path (CSRF header, same-origin)', async () => {
  let healthRequest;
  const { api } = createHarness((route, options) => {
    if (route === '/api/health') { healthRequest = options; return Promise.resolve(HEALTH_OK()); }
    return Promise.reject(new TypeError('failed to fetch'));
  });
  await assert.rejects(() => api('/api/relay/native/api/agents'), /Read unavailable/);
  assert.equal(healthRequest.credentials, 'same-origin');
  assert.equal(healthRequest.headers['X-Trial-CSRF'], 'synthetic-csrf');
});

test('excluded routes/methods never health-probe and still clearPrivate', async () => {
  const excluded = [
    ['/api/tasks', undefined],
    ['/api/tasks/t-1/message', { method: 'POST' }],
    ['/api/inference/approve', { method: 'POST' }],
    ['/relay/api/agents/a-1/sessions/s-1/messages', { method: 'POST' }],
    ['/api/relay/codex/history', { method: 'GET' }],
    ['/api/relay/codex/catalog', { method: 'GET' }],
    ['/api/relay/other', undefined],
  ];
  for (const [route, options] of excluded) {
    const { api, state } = createHarness((r, o) => {
      if (r === '/api/health') return Promise.resolve(HEALTH_OK());
      return Promise.reject(new TypeError('failed to fetch'));
    });
    await assert.rejects(() => api(route, options), err => /Local app unreachable or observation timed out/.test(err.message));
    assert.equal(state.clears, 1, `${route} must keep original clear behavior`);
    assert.ok(!state.fetchCalls.some(c => c.route === '/api/health'), `${route} must not health-probe`);
  }
});

test('original 401/403 clears with no health probe', async () => {
  for (const status of [401, 403]) {
    const { api, state } = createHarness(() => Promise.resolve(jsonResponse({}, status)));
    await assert.rejects(() => api('/api/relay/native/api/agents'), err => err.constructor?.name === 'SessionAuthorizationError');
    assert.equal(state.clears, 1);
    assert.equal(state.fetchCalls.length, 1);
    assert.ok(!state.fetchCalls.some(c => c.route === '/api/health'));
  }
});

test('health 401 clears once; health failure/malformed JSON keeps original clear', async () => {
  {
    const { api, state } = createHarness(route => route === '/api/health'
      ? Promise.resolve(jsonResponse({}, 401))
      : Promise.reject(new TypeError('failed to fetch')));
    await assert.rejects(() => api('/api/relay/native/api/agents'), /Local app unreachable or observation timed out/);
    assert.equal(state.clears, 1, 'health 401 clears; replacement is not double-cleared');
    assert.equal(state.fetchCalls.length, 2);
  }
  for (const health of [
    () => Promise.reject(new TypeError('health unreachable')),
    () => Promise.resolve(textResponse('not json')),
  ]) {
    const { api, state } = createHarness(route => route === '/api/health' ? health() : Promise.reject(new TypeError('failed to fetch')));
    await assert.rejects(() => api('/api/relay/native/api/agents'), /Local app unreachable or observation timed out/);
    assert.equal(state.clears, 1);
  }
});

test('concurrent eligible failures coalesce one successful in-flight health probe', async () => {
  let resolveHealth;
  const {api,state}=createHarness(route=>route==='/api/health'
    ? new Promise(resolve=>{resolveHealth=resolve;}) : Promise.reject(new TypeError('failed read')));
  const checks=Promise.all([
    assert.rejects(api('/api/relay/native/api/agents'),/Read unavailable/),
    assert.rejects(api('/api/node-probes'),/Read unavailable/),
  ]);
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(typeof resolveHealth,'function');resolveHealth(HEALTH_OK());await checks;
  assert.equal(state.fetchCalls.filter(c=>c.route==='/api/health').length,1);
  assert.equal(state.clears,0);
});

test('completed probe is not cached and never extends expiry or replays reads', async () => {
  const {api,state}=createHarness(route=>route==='/api/health'?Promise.resolve(HEALTH_OK()):Promise.reject(new TypeError('failed read')));
  const originalDemo=state.demo,expiry=state.demo.expiresAt;
  for(const route of ['/api/service-connections','/api/worker-activity'])await assert.rejects(api(route),/Read unavailable/);
  assert.deepEqual(state.fetchCalls.map(c=>c.route),['/api/service-connections','/api/health','/api/worker-activity','/api/health']);
  assert.equal(state.demo,originalDemo);assert.equal(state.demo.expiresAt,expiry);assert.equal(state.clears,0);
});

for(const completion of ['success','failure','denial'])test(`replacement session survives stale health ${completion}`,async()=>{
  let settle;
  const {api,state}=createHarness(route=>route==='/api/health'
    ?new Promise((resolve,reject)=>{settle={resolve,reject};}):Promise.reject(new TypeError('failed read')));
  const check=assert.rejects(api('/api/relay/native/api/agents'),/Local app unreachable or observation timed out/);
  await new Promise(resolve=>setImmediate(resolve));
  const replacement={csrfToken:'synthetic-new',expiresAt:Date.now()+600000};
  state.generation++;state.demo=replacement;
  if(completion==='failure')settle.reject(new TypeError('health failed'));
  else settle.resolve(jsonResponse({},completion==='denial'?403:200));
  await check;assert.equal(state.demo,replacement);assert.equal(state.clears,0);assert.equal(state.admitted,true);
});

for(const flag of ['workspaceLocked','admitted','hidden','offline','expired'])test(`health success cannot excuse ${flag} changing midflight`,async()=>{
  let resolveHealth;
  const {api,state,sandbox}=createHarness(route=>route==='/api/health'
    ?new Promise(resolve=>{resolveHealth=resolve;}):Promise.reject(new TypeError('failed read')));
  const check=assert.rejects(api('/api/relay/native/api/agents'),/Local app unreachable or observation timed out/);
  await new Promise(resolve=>setImmediate(resolve));
  if(flag==='workspaceLocked')state.workspaceLocked=true;
  if(flag==='admitted')state.admitted=false;
  if(flag==='hidden')state.lifecycleSuspended=true;
  if(flag==='offline')sandbox.navigator.onLine=false;
  if(flag==='expired')state.demo.expiresAt=Date.now()-1;
  resolveHealth(HEALTH_OK());await check;assert.equal(state.clears,1);assert.equal(state.demo,undefined);
});

test('preflight hidden/offline/expired/missing proof refuses without any network',async()=>{
  for(const flag of ['hidden','offline','expired','missing']){
    const h=createHarness(()=>{throw Error('preflight must not fetch');});
    if(flag==='hidden')h.state.lifecycleSuspended=true;
    if(flag==='offline')h.sandbox.navigator.onLine=false;
    if(flag==='expired')h.state.demo.expiresAt=Date.now()-1;
    if(flag==='missing')h.state.demo=undefined;
    await assert.rejects(h.api('/api/node-probes'),/Local task session admission required/);
    assert.equal(h.state.fetchCalls.length,0);assert.equal(h.state.clears,flag==='missing'?0:1);
  }
});

test('unadmitted or locked context never starts a health probe',async()=>{
  for(const flag of ['admitted','workspaceLocked']){
    const h=createHarness(()=>Promise.reject(new TypeError('failed read')));
    h.state[flag]=flag==='workspaceLocked';
    await assert.rejects(h.api('/api/node-probes'),/Local app unreachable or observation timed out/);
    assert.equal(h.state.fetchCalls.length,1);assert.equal(h.state.clears,1);
  }
});

test('all admitted read routes isolate, wrong methods and health itself never recurse',async()=>{
  const routes=['/api/relay/native/api/agents','/relay/api/agents/a/sessions','/relay/api/agents/a/sessions/b/messages?after=3',
    '/api/relay/codex/status','/api/inference/status','/api/inference-observation','/api/node-probes','/api/service-connections','/api/worker-activity'];
  for(const route of routes){
    const h=createHarness(r=>r==='/api/health'?Promise.resolve(HEALTH_OK()):Promise.reject(new TypeError('failed read')));
    await assert.rejects(h.api(route),/Read unavailable/);assert.equal(h.state.clears,0);assert.equal(h.state.fetchCalls.length,2);
  }
  for(const route of [...routes,'/api/health']){
    const h=createHarness(()=>Promise.reject(new TypeError('transport failed')));
    await assert.rejects(h.api(route,{method:'POST'}),/Local app unreachable or observation timed out/);
    assert.equal(h.state.fetchCalls.length,1);assert.equal(h.state.clears,1);
  }
  const h=createHarness(()=>Promise.reject(new TypeError('health failed')));
  await assert.rejects(h.api('/api/health'),/Local app unreachable or observation timed out/);
  assert.equal(h.state.fetchCalls.length,1);assert.equal(h.state.clears,1);
});

// The deployed server accepts BOTH read endpoints via POST only.
test('native catalog POST is read-only, checked once and never replayed',async()=>{
  const h=createHarness(r=>r==='/api/health'?Promise.resolve(HEALTH_OK()):Promise.reject(new TypeError('failed read')));
  await assert.rejects(h.api('/api/relay/codex/catalog',{method:'POST',body:'{}'}),/Read unavailable/);
  assert.deepEqual(h.state.fetchCalls.map(c=>[c.route,c.method]),[['/api/relay/codex/catalog','POST'],['/api/health','GET']]);
  assert.equal(h.state.clears,0);
});
