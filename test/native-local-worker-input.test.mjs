// Focused parser tests for the optional native Mesh local worker status binding.
// Inactive source integration only: filesystem pinning is verified, the dummy
// python fixture is NEVER executed and observe() is never invoked here.
import test from 'node:test';
import assert from 'node:assert/strict';
import { PassThrough } from 'node:stream';
import { createHash } from 'node:crypto';
import { mkdtemp, writeFile, realpath, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import {
  readNativeMeshInput,
  readNativeRecallInput,
  startNativeMesh,
  frameSchema,
} from '../integrations/native-mind-mesh-entry.mjs';

const SYNTHETIC_RECALL_OPTIONS = {
  baseUrl: 'http://127.0.0.1:12345/',
  token: 'synthetic-pipe-only-token',
  binding: {
    servicePrincipal: 'mesh-recall',
    storeId: '00000000-0000-4000-8000-000000000001',
    environment: 'synthetic',
    scopeId: 'project/onoes-mind/shared',
    reviewRef: 'fixture:not-live-approval',
  },
};

const BINDING_SCHEMA = 'onoes-local-worker-status-binding/v1';
const sha256Hex = text => createHash('sha256').update(text).digest('hex');

function frameInput(text) {
  // No subprocesses when decoding: an in-memory pipe supplies the frame only.
  const input = new PassThrough();
  input.end(Buffer.from(text, 'utf8'));
  return input;
}

async function createFixture(extraFrameFields = {}) {
  // Canonicalize the temp dir AFTER mkdtemp so native Windows backslash paths
  // (and POSIX paths) compare equal to fs.realpath output.
  const dir = await realpath(await mkdtemp(join(tmpdir(), 'onoes-native-worker-input-')));
  const pins = [
    ['python', 'python fixture: never executed by these tests\n'],
    ['entry', 'entry fixture: status CLI placeholder\n'],
    ['task', 'task fixture: harmless bytes\n'],
    ['runtime', 'runtime fixture: harmless bytes\n'],
  ];
  const binding = { schema: BINDING_SCHEMA };
  for (const [name, bytes] of pins) {
    const filePath = join(dir, `${name}.dat`);
    await writeFile(filePath, bytes);
    binding[`${name}Path`] = filePath;
    binding[`${name}Sha256`] = sha256Hex(bytes);
  }
  return { dir, binding, frame: JSON.stringify({ schema: frameSchema, mindRecallOptions: SYNTHETIC_RECALL_OPTIONS, localWorkerStatusBinding: binding, ...extraFrameFields }) };
}

async function cleanup(dir) {
  // Remove only the fixture directory this suite owns.
  await rm(dir, { recursive: true, force: true, maxRetries: 3 });
}

test('legacy recall frame with optional binding yields identical recall options plus observe callback', async () => {
  const { dir, frame } = await createFixture();
  try {
    const approved = await readNativeMeshInput(frameInput(frame));
    assert.deepEqual(approved.mindRecallOptions, SYNTHETIC_RECALL_OPTIONS);
    assert.equal(typeof approved.localWorkerObservationOptions?.observe, 'function');
    // The binding itself — schema, paths and digests — is never returned onward.
    const serialized = JSON.stringify(approved);
    assert.ok(!serialized.includes(BINDING_SCHEMA));
    assert.ok(!serialized.includes(dir));
    for (const key of Object.keys(approved)) assert.notEqual(key, 'localWorkerStatusBinding');
  } finally {
    await cleanup(dir);
  }
});

test('frame without the optional field keeps old behavior: no callback, no default binding', async () => {
  const plain = JSON.stringify({ schema: frameSchema, mindRecallOptions: SYNTHETIC_RECALL_OPTIONS });
  const approved = await readNativeMeshInput(frameInput(plain));
  assert.deepEqual(approved.mindRecallOptions, SYNTHETIC_RECALL_OPTIONS);
  assert.ok(!Object.hasOwn(approved, 'localWorkerObservationOptions'));
  assert.deepEqual(Object.keys(approved), ['mindRecallOptions']);
});

test('readNativeRecallInput rejects the binding: unknown field, never silently ignored', async () => {
  const { dir, frame } = await createFixture();
  try {
    await assert.rejects(readNativeRecallInput(frameInput(frame)), /could not be verified/);
  } finally {
    await cleanup(dir);
  }
});

test('invalid binding descriptor refuses generically without echoing paths or digests', async () => {
  const { dir, binding } = await createFixture();
  try {
    for (const mutate of [
      b => { b.schema = 'onoes-local-worker-status-binding/v2'; },
      b => { delete b.taskSha256; },
      b => { b.pythonSha256 = 'z'.repeat(64); },
      b => { b.entryPath = 'relative/entry.dat'; },
      b => { b.extraKey = 'x'; },
    ]) {
      const broken = structuredClone(binding);
      mutate(broken);
      const frame = JSON.stringify({ schema: frameSchema, mindRecallOptions: SYNTHETIC_RECALL_OPTIONS, localWorkerStatusBinding: broken });
      let error;
      try { await readNativeMeshInput(frameInput(frame)); } catch (cause) { error = cause; }
      assert.ok(error instanceof Error, 'refusal expected');
      assert.equal(error.message, 'Native Mesh input could not be verified.');
      assert.ok(!error.message.includes(dir));
    }
  } finally {
    await cleanup(dir);
  }
});

test('mutating one pinned file before decode refuses', async () => {
  const { dir, binding } = await createFixture();
  try {
    await writeFile(binding.entryPath, 'tampered bytes before decode\n');
    const frame = JSON.stringify({ schema: frameSchema, mindRecallOptions: SYNTHETIC_RECALL_OPTIONS, localWorkerStatusBinding: binding });
    await assert.rejects(readNativeMeshInput(frameInput(frame)), /could not be verified/);
  } finally {
    await cleanup(dir);
  }
});

test('binding does not relax existing unknown field or base schema restrictions', async () => {
  const { dir, frame } = await createFixture({ unknownField: 'x' });
  try {
    await assert.rejects(readNativeMeshInput(frameInput(frame)), /could not be verified/);
    const wrongSchema = frame.replace(frameSchema, 'onoes-mesh-native-recall-input/v0');
    await assert.rejects(readNativeMeshInput(frameInput(wrongSchema)), /could not be verified/);
  } finally {
    await cleanup(dir);
  }
});

test('unfinished pipe still times out and refuses', async () => {
  const input = new PassThrough();
  input.write(Buffer.from('{"schema":"onoes-mesh-native-recall-input/v1"', 'utf8'));
  // No end(): the requireEOF deadline must fire, not a partial-frame accept.
  await assert.rejects(readNativeMeshInput(input, { timeoutMs: 200 }), /could not be verified/);
});

test('trailing second frame is refused', async () => {
  const base = JSON.stringify({ schema: frameSchema, mindRecallOptions: SYNTHETIC_RECALL_OPTIONS });
  await assert.rejects(readNativeMeshInput(frameInput(`${base}\n${base}`)), /could not be verified/);
});

test('startNativeMesh refuses appOptions.localWorkerObservationOptions before waiting for input', async () => {
  let inputTouched = false;
  const input = new PassThrough();
  input.on('data', () => { inputTouched = true; });
  await assert.rejects(
    startNativeMesh({ input, appOptions: { localWorkerObservationOptions: { observe: async () => ({}) } } }),
    /could not be verified/,
  );
  assert.equal(inputTouched, false);
});
