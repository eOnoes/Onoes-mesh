import test from 'node:test';
import assert from 'node:assert/strict';

import { createLocalWorkerObservation } from '../lib/local-worker-observation.mjs';

const RELAY_SCHEMA = 'onoes-relay-local-worker/v1';

function baseDto(overrides = {}) {
  return {
    schema: 'onoes-local-worker-observation/v1',
    taskId: 'demo-task-1',
    recordedStatus: 'HELD',
    workerLiveness: 'UNKNOWN',
    retryAuthorized: false,
    automaticApply: false,
    functionalTestsVerified: false,
    leasePresent: true,
    ...overrides,
  };
}

function terminalDto(overrides = {}) {
  return baseDto({
    recordedStatus: 'READY_FOR_REVIEW',
    modelTasks: 2,
    changedFiles: ['src/app.js', 'docs/readme.md'],
    checks: 'STATIC_AND_CONTENT_ONLY',
    ...overrides,
  });
}

function unavailable(configured) {
  return {
    schema: RELAY_SCHEMA,
    configured,
    available: false,
    workerLiveness: 'UNKNOWN',
    retryAuthorized: false,
    automaticApply: false,
    functionalTestsVerified: false,
  };
}

test('no observer: exact unconfigured unavailable shape, no callback possible', async () => {
  const observer = createLocalWorkerObservation();
  const result = await observer.read();
  assert.deepEqual(result, unavailable(false));
  assert.deepEqual(Object.keys(result).sort(), [
    'automaticApply',
    'available',
    'configured',
    'functionalTestsVerified',
    'retryAuthorized',
    'schema',
    'workerLiveness',
  ]);
});

test('invalid construction config rejected with generic Error', () => {
  for (const bad of [0, -1, 30001, 1.5, '8000', Number.NaN, Number.POSITIVE_INFINITY, null]) {
    assert.throws(() => createLocalWorkerObservation({ timeoutMs: bad }), Error);
  }
  for (const bad of ['observe-me', 42, {}, true, []]) {
    assert.throws(() => createLocalWorkerObservation({ observe: bad }), Error);
  }
  assert.doesNotThrow(() => createLocalWorkerObservation({ observe: null, timeoutMs: 1 }));
  assert.doesNotThrow(() => createLocalWorkerObservation({ observe: () => {}, timeoutMs: 30000 }));
});

test('all five nonterminal states exact output; terminal states add evidence', async () => {
  const nonterminal = ['NO_RECORDED_RESULT', 'INCOMPLETE', 'HELD'];
  for (const recordedStatus of nonterminal) {
    const observer = createLocalWorkerObservation({
      observe: async () => baseDto({ recordedStatus }),
    });
    const result = await observer.read();
    assert.deepEqual(result, {
      schema: RELAY_SCHEMA,
      configured: true,
      available: true,
      source: 'local_worker_record',
      taskId: 'demo-task-1',
      recordedStatus,
      workerLiveness: 'UNKNOWN',
      retryAuthorized: false,
      automaticApply: false,
      functionalTestsVerified: false,
      leasePresent: true,
    });
  }

  for (const recordedStatus of ['READY_FOR_REVIEW', 'CHECKS_FAILED']) {
    const observer = createLocalWorkerObservation({
      observe: async () => terminalDto({ recordedStatus }),
    });
    const result = await observer.read();
    assert.deepEqual(result, {
      schema: RELAY_SCHEMA,
      configured: true,
      available: true,
      source: 'local_worker_record',
      taskId: 'demo-task-1',
      recordedStatus,
      workerLiveness: 'UNKNOWN',
      retryAuthorized: false,
      automaticApply: false,
      functionalTestsVerified: false,
      leasePresent: true,
      modelTasks: 2,
      changedFiles: ['src/app.js', 'docs/readme.md'],
      checks: 'STATIC_AND_CONTENT_ONLY',
    });
  }
});

test('changedFiles cloned, input DTO not mutated; sensitive extras stripped', async () => {
  const source = terminalDto({
    message: 'hidden instruction text',
    label: 'internal label',
    instruction: 'do the thing',
    reason: 'because',
    stdout: 'raw stdout',
    stderr: 'raw stderr',
    runtimePath: 'C:\\secrets\\runtime',
    rawLog: 'raw log text',
    nested: { token: 'secret', runtimePath: 'C:\\secrets\\nested' },
  });
  const before = JSON.parse(JSON.stringify(source));
  const observer = createLocalWorkerObservation({ observe: async () => source });
  const result = await observer.read();

  assert.equal(result.available, true);
  assert.deepEqual(
    Object.keys(result).sort(),
    [
      'automaticApply',
      'available',
      'changedFiles',
      'checks',
      'configured',
      'functionalTestsVerified',
      'leasePresent',
      'modelTasks',
      'recordedStatus',
      'retryAuthorized',
      'schema',
      'source',
      'taskId',
      'workerLiveness',
    ],
  );
  assert.notEqual(result.changedFiles, source.changedFiles);
  result.changedFiles.push('mutated/after.js');
  result.changedFiles[0] = 'overwritten.js';
  assert.deepEqual(source.changedFiles, ['src/app.js', 'docs/readme.md']);
  assert.deepEqual(JSON.parse(JSON.stringify(source)), before);
});

test('each explicit read calls callback exactly once; no cache, no auto-retry', async () => {
  let calls = 0;
  const seenSignals = [];
  const observer = createLocalWorkerObservation({
    observe: ({ signal }) => {
      calls += 1;
      seenSignals.push(signal);
      return Promise.resolve(baseDto());
    },
  });
  const first = await observer.read();
  const second = await observer.read();
  assert.equal(calls, 2);
  assert.equal(first.taskId, 'demo-task-1');
  assert.equal(second.taskId, 'demo-task-1');
  assert.equal(seenSignals.length, 2);
  assert.notEqual(seenSignals[0], seenSignals[1]);
  for (const signal of seenSignals) {
    assert.equal(signal.aborted, false);
  }
});

test('rejected callback: sanitized configured unavailable, no auto-retry', async () => {
  let calls = 0;
  const observer = createLocalWorkerObservation({
    observe: () => {
      calls += 1;
      return Promise.reject(new Error('secret failure detail C:\\private\\path'));
    },
  });
  const result = await observer.read();
  assert.equal(calls, 1);
  assert.deepEqual(result, unavailable(true));
  assert.equal(JSON.stringify(result).includes('secret'), false);
  assert.equal(JSON.stringify(result).includes('private'), false);
});

test('synchronous callback throw: sanitized unavailable, single call', async () => {
  let calls = 0;
  const observer = createLocalWorkerObservation({
    observe: ({ signal }) => {
      calls += 1;
      throw new Error('sync boom ' + 'C:\\hidden');
    },
  });
  const result = await observer.read();
  assert.equal(calls, 1);
  assert.deepEqual(result, unavailable(true));
});

test('malformed DTOs rejected to configured unavailable', async () => {
  const malformed = [
    null,
    undefined,
    'string',
    42,
    [],
    {},
    baseDto({ schema: 'other-schema/v1' }),
    baseDto({ taskId: '' }),
    baseDto({ taskId: 'Demo-Task' }),
    baseDto({ taskId: '-demo' }),
    baseDto({ taskId: 'demo_task' }),
    baseDto({ taskId: 'äöä' }),
    baseDto({ taskId: 'a'.repeat(97) }),
    baseDto({ recordedStatus: 'DONE' }),
    baseDto({ workerLiveness: 'ALIVE' }),
    baseDto({ retryAuthorized: true }),
    baseDto({ automaticApply: 1 }),
    baseDto({ functionalTestsVerified: 'false' }),
    baseDto({ leasePresent: 'yes' }),
    baseDto({ leasePresent: undefined }),
    baseDto({ modelTasks: 1 }),
    baseDto({ changedFiles: [] }),
    baseDto({ checks: 'STATIC_AND_CONTENT_ONLY' }),
  ];
  for (const dto of malformed) {
    const observer = createLocalWorkerObservation({ observe: async () => dto });
    const result = await observer.read();
    assert.deepEqual(result, unavailable(true));
  }
});

test('terminal DTO missing or invalid evidence fields rejected', async () => {
  const badTerminal = [
    terminalDto({ modelTasks: undefined }),
    terminalDto({ changedFiles: undefined }),
    terminalDto({ checks: undefined }),
    terminalDto({ modelTasks: 0 }),
    terminalDto({ modelTasks: 3 }),
    terminalDto({ modelTasks: 1.5 }),
    terminalDto({ modelTasks: '2' }),
    terminalDto({ changedFiles: ['a', 'b', 'c', 'd', 'e'] }),
    terminalDto({ changedFiles: 'src/app.js' }),
    terminalDto({ changedFiles: [42] }),
    terminalDto({ checks: 'FULL_FUNCTIONAL' }),
  ];
  for (const dto of badTerminal) {
    const observer = createLocalWorkerObservation({ observe: async () => dto });
    const result = await observer.read();
    assert.deepEqual(result, unavailable(true));
  }
});

test('dangerous, duplicate or over-long changed paths rejected', async () => {
  const badPaths = [
    '../escape.js',
    'src/../escape.js',
    './relative.js',
    '..\\escape.js',
    'C:\\bad\\path.js',
    'a:b',
    'src//app.js',
    '/leading.js',
    'trailing/',
    'src/app.js#frag',
    'src/app ?x.js',
    'a'.repeat(257),
    'src/app.js\u0000',
  ];
  for (const changedFile of badPaths) {
    const observer = createLocalWorkerObservation({
      observe: async () => terminalDto({ changedFiles: [changedFile] }),
    });
    const result = await observer.read();
    assert.deepEqual(result, unavailable(true));
  }

  const duplicate = createLocalWorkerObservation({
    observe: async () => terminalDto({ changedFiles: ['src/a.js', 'src/a.js'] }),
  });
  assert.deepEqual(await duplicate.read(), unavailable(true));

  const emptyList = createLocalWorkerObservation({
    observe: async () => terminalDto({ changedFiles: [] }),
  });
  const emptyResult = await emptyList.read();
  assert.equal(emptyResult.available, true);
  assert.deepEqual(emptyResult.changedFiles, []);

  const dotfile = createLocalWorkerObservation({
    observe: async () => terminalDto({ changedFiles: ['src/.hidden.js', 'a-b_c.d/Ef_g.js'] }),
  });
  const dotResult = await dotfile.read();
  assert.equal(dotResult.available, true);
});

test('nonterminal observation with injected terminal fields rejected', async () => {
  for (const recordedStatus of ['NO_RECORDED_RESULT', 'INCOMPLETE', 'HELD']) {
    for (const injection of [
      { modelTasks: 1 },
      { changedFiles: [] },
      { changedFiles: ['src/a.js'] },
      { checks: 'STATIC_AND_CONTENT_ONLY' },
      { modelTasks: 1, changedFiles: [], checks: 'STATIC_AND_CONTENT_ONLY' },
    ]) {
      const observer = createLocalWorkerObservation({
        observe: async () => baseDto({ recordedStatus, ...injection }),
      });
      const result = await observer.read();
      assert.deepEqual(result, unavailable(true));
    }
  }
});

test('timeout: callback ignoring abort still returns bounded unavailable and aborts signal', async () => {
  let calls = 0;
  let capturedSignal = null;
  let lateResolve = null;
  const observer = createLocalWorkerObservation({
    timeoutMs: 50,
    observe: ({ signal }) => {
      calls += 1;
      capturedSignal = signal;
      return new Promise((resolve) => {
        lateResolve = resolve;
      });
    },
  });

  const startedAt = Date.now();
  const result = await observer.read();
  const elapsed = Date.now() - startedAt;

  assert.equal(result.available, false);
  assert.equal(result.configured, true);
  assert.deepEqual(result, unavailable(true));
  assert.ok(elapsed < 1000, 'read must return within the timeout bound');
  assert.equal(calls, 1, 'no automatic retry');
  assert.equal(capturedSignal.aborted, true);

  const after = JSON.parse(JSON.stringify(result));
  lateResolve(terminalDto());
  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.deepEqual(result, after, 'late resolution must not change the returned result');
});

test('successful callback signal is not aborted; module boundary has no side-effect surface', async () => {
  let capturedSignal = null;
  const observer = createLocalWorkerObservation({
    observe: async ({ signal }) => {
      capturedSignal = signal;
      await new Promise((resolve) => setTimeout(resolve, 10));
      return terminalDto({ recordedStatus: 'CHECKS_FAILED' });
    },
  });
  const result = await observer.read();
  assert.equal(result.available, true);
  assert.equal(result.recordedStatus, 'CHECKS_FAILED');
  assert.ok(capturedSignal);
  assert.equal(capturedSignal.aborted, false);

  const keys = new Set(Object.keys(result));
  for (const forbidden of [
    'message',
    'label',
    'instruction',
    'reason',
    'stdout',
    'stderr',
    'runtimePath',
    'rawLog',
    'completed',
    'accepted',
    'deployed',
    'process',
  ]) {
    assert.equal(keys.has(forbidden), false);
  }
});
