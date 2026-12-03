// Focused synthetic tests for the pinned native read-only status adapter.
// Real disposable temp files under os.tmpdir(); execute is an in-process stub.
// No real processes, models, services or production data.

import test from 'node:test';
import assert from 'node:assert/strict';

import { createHash } from 'node:crypto';
import {
  mkdtemp,
  mkdir,
  writeFile,
  readFile,
  symlink,
  rm,
  realpath,
} from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, isAbsolute, normalize } from 'node:path';

import { createPinnedLocalWorkerStatus } from '../integrations/local-worker-status-native.mjs';
import { createLocalWorkerObservation } from '../lib/local-worker-observation.mjs';

const GENERIC_MESSAGE = 'Local worker status could not be verified.';

function sha256Hex(text) {
  return createHash('sha256').update(text).digest('hex');
}

function makeStubExec(out) {
  const calls = [];
  const execute = async (command, args, options) => {
    calls.push({ command, args, options });
    return out;
  };
  return { execute, calls };
}

function syntheticDto(recordedStatus = 'HELD') {
  const dto = {
    schema: 'onoes-local-worker-observation/v1',
    taskId: 'demo-task',
    recordedStatus,
    leasePresent: false,
    workerLiveness: 'UNKNOWN',
    retryAuthorized: false,
    automaticApply: false,
    functionalTestsVerified: false,
  };
  // Terminal statuses (READY_FOR_REVIEW / CHECKS_FAILED) must carry terminal evidence;
  // nonterminal statuses (HELD / INCOMPLETE) must omit these fields entirely.
  if (recordedStatus === 'READY_FOR_REVIEW' || recordedStatus === 'CHECKS_FAILED') {
    dto.modelTasks = 1;
    dto.changedFiles = [];
    dto.checks = 'STATIC_AND_CONTENT_ONLY';
  }
  return dto;
}

async function createFixture() {
  const rawDir = await mkdtemp(join(tmpdir(), 'lw-status-'));
  // os.tmpdir() may hand back an 8.3-shortened path (C:/Users/EMITCH~1/...) while
  // fs.realpath returns the canonical long path (C:/Users/eMitchell109/...).
  // Build every fixture path from the CANONICAL directory so the adapter's
  // realpath-vs-selected-path equivalence check reflects a true owner path.
  const dir = await realpath(rawDir);
  const nested = join(dir, 'nested');
  await mkdir(nested);
  const files = {
    pythonPath: join(dir, 'python.bin'),
    entryPath: join(nested, 'entry.py'),
    taskPath: join(dir, 'task.json'),
    runtimePath: join(dir, 'runtime.bin'),
  };
  const contents = {
    pythonPath: 'PINNED-PYTHON-ONE',
    entryPath: 'PINNED-ENTRY-TWO',
    taskPath: 'PINNED-TASK-THREE',
    runtimePath: 'PINNED-RUNTIME-FOUR',
  };
  for (const [key, path] of Object.entries(files)) {
    await writeFile(path, contents[key]);
  }
  const binding = {
    schema: 'onoes-local-worker-status-binding/v1',
    pythonPath: files.pythonPath,
    pythonSha256: sha256Hex(contents.pythonPath),
    entryPath: files.entryPath,
    entrySha256: sha256Hex(contents.entryPath),
    taskPath: files.taskPath,
    taskSha256: sha256Hex(contents.taskPath),
    runtimePath: files.runtimePath,
    runtimeSha256: sha256Hex(contents.runtimePath),
  };
  return { dir, files, contents, binding };
}

async function rejectsGeneric(promise) {
  await assert.rejects(promise, (error) => {
    assert.ok(error instanceof Error);
    assert.equal(error.message, GENERIC_MESSAGE);
    return true;
  });
}

test('factory construction performs zero subprocesses; each observe executes exactly once', async () => {
  const { dir, binding } = await createFixture();
  try {
    const { execute, calls } = makeStubExec({ stdout: JSON.stringify(syntheticDto()) });
    const observe = await createPinnedLocalWorkerStatus(binding, { execute });
    assert.equal(calls.length, 0);

    const first = await observe();
    assert.deepEqual(first, syntheticDto());
    assert.equal(calls.length, 1);

    await observe();
    assert.equal(calls.length, 2); // one exec per explicit read, no caching, no retries
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('exact FIXED command, args and options; no shell, no env config', async () => {
  const { dir, binding } = await createFixture();
  try {
    const { execute, calls } = makeStubExec({ stdout: JSON.stringify(syntheticDto()) });
    const observe = await createPinnedLocalWorkerStatus(binding, { execute });
    const controller = new AbortController();
    await observe({ signal: controller.signal });

    const call = calls[0];
    assert.equal(call.command, binding.pythonPath);
    assert.deepEqual(call.args, [
      '-X',
      'utf8',
      '-I',
      '-B',
      binding.entryPath,
      'status',
      '--task',
      binding.taskPath,
      '--runtime',
      binding.runtimePath,
      '--runtime-sha256',
      binding.runtimeSha256,
    ]);
    assert.equal(call.options.encoding, 'utf8');
    assert.equal(call.options.windowsHide, true);
    assert.equal(call.options.timeout, 7000);
    assert.equal(call.options.maxBuffer, 16384);
    assert.equal(call.options.signal, controller.signal);
    assert.notEqual(call.options.shell, true);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('code pins: wrong digest rejects construction; metadata pins: construction succeeds, observe refuses; mutation after creation blocks exec', async () => {
  const { dir, files, contents, binding } = await createFixture();
  try {
    const keys = ['pythonPath', 'entryPath', 'taskPath', 'runtimePath'];
    const codeKeys = new Set(['pythonPath', 'entryPath']);
    const digestKey = {
      pythonPath: 'pythonSha256',
      entryPath: 'entrySha256',
      taskPath: 'taskSha256',
      runtimePath: 'runtimeSha256',
    };

    for (const key of keys) {
      // (a) Construction with a wrong CODE digest (python/entry) must be rejected
      //     generically. A wrong task/runtime METADATA digest must ALLOW construction:
      //     metadata is not read at creation; the next explicit observe must refuse
      //     BEFORE executing.
      const wrongDigest = { ...binding, [digestKey[key]]: sha256Hex('WRONG-DIGEST-FOR-' + key) };
      const { execute: wrongExec, calls: wrongCalls } = makeStubExec({
        stdout: JSON.stringify(syntheticDto()),
      });
      if (codeKeys.has(key)) {
        await rejectsGeneric(createPinnedLocalWorkerStatus(wrongDigest, { execute: wrongExec }));
        assert.equal(wrongCalls.length, 0); // zero subprocesses on the rejected construction
      } else {
        // Must NOT throw: valid code pins, only optional metadata digest is wrong.
        const observeWrongMeta = await createPinnedLocalWorkerStatus(wrongDigest, {
          execute: wrongExec,
        });
        assert.ok(typeof observeWrongMeta === 'function');
        assert.equal(wrongCalls.length, 0); // construction reads no metadata files
        await rejectsGeneric(observeWrongMeta());
        assert.equal(wrongCalls.length, 0); // metadata mismatch refused before execute
      }

      // (b) Good construction, then mutate exactly this pinned file with the binding
      //     digests untouched: observe must reject BEFORE executing, then restore.
      const { execute, calls } = makeStubExec({ stdout: JSON.stringify(syntheticDto()) });
      const observe = await createPinnedLocalWorkerStatus(binding, { execute });
      await observe();
      assert.equal(calls.length, 1);

      const original = await readFile(files[key]);
      await writeFile(files[key], 'TAMPERED-BYTES');
      await rejectsGeneric(observe());
      assert.equal(calls.length, 1); // verification failed before execute

      await writeFile(files[key], original); // restore original bytes for the next iteration
      await observe();
      assert.equal(calls.length, 2); // restored pin verifies and executes again
    }

    // Sanity: every fixture file still hashes to its pinned digest after all restores.
    for (const key of keys) {
      assert.equal(sha256Hex(await readFile(files[key])), binding[digestKey[key]]);
    }
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('mutating the input binding after construction cannot alter calls', async () => {
  const { dir, binding } = await createFixture();
  try {
    const originalTaskPath = binding.taskPath;
    const originalRuntimeSha = binding.runtimeSha256;
    const { execute, calls } = makeStubExec({ stdout: JSON.stringify(syntheticDto()) });
    const observe = await createPinnedLocalWorkerStatus(binding, { execute });

    binding.taskPath = join(dir, 'evil-task.json');
    binding.runtimeSha256 = '0'.repeat(64);
    binding.pythonPath = join(dir, 'evil-python');

    await observe();
    const call = calls[0];
    // args: [-X utf8 -I -B <entry> status --task <task> --runtime <runtime> --runtime-sha256 <sha>]
    //        0   1   2 3   4      5      6      7        8        9        10              11
    assert.equal(call.args[6], '--task');
    assert.equal(call.args[7], originalTaskPath);
    assert.equal(call.args[8], '--runtime');
    assert.equal(call.args[10], '--runtime-sha256');
    assert.equal(call.args[11], originalRuntimeSha);
    assert.notEqual(call.command, binding.pythonPath);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('invalid binding shapes, schemas, paths and digests are rejected', async () => {
  const { dir, binding } = await createFixture();
  try {
    const { execute } = makeStubExec({ stdout: '{}' });

    await assert.rejects(createPinnedLocalWorkerStatus(null, { execute }), TypeError);
    await assert.rejects(createPinnedLocalWorkerStatus('binding', { execute }), TypeError);
    await assert.rejects(createPinnedLocalWorkerStatus([], { execute }), TypeError);
    await assert.rejects(
      createPinnedLocalWorkerStatus({ ...binding, schema: 'other/v1' }, { execute }),
      TypeError,
    );
    await assert.rejects(
      createPinnedLocalWorkerStatus({ ...binding, extraKey: 'x' }, { execute }),
      TypeError,
    );
    const missing = { ...binding };
    delete missing.runtimeSha256;
    await assert.rejects(createPinnedLocalWorkerStatus(missing, { execute }), TypeError);
    await assert.rejects(
      createPinnedLocalWorkerStatus({ ...binding, pythonPath: 'relative/python.bin' }, { execute }),
      TypeError,
    );
    await assert.rejects(
      createPinnedLocalWorkerStatus({ ...binding, entryPath: join(dir, 'bad\nname.py') }, { execute }),
      TypeError,
    );
    await assert.rejects(
      createPinnedLocalWorkerStatus({ ...binding, taskPath: '' }, { execute }),
      TypeError,
    );
    // Missing task METADATA file: structurally valid binding, so construction now
    // SUCCEEDS (metadata is not read at creation); the explicit observe refuses.
    const { execute: missingTaskExec, calls: missingTaskCalls } = makeStubExec({
      stdout: JSON.stringify(syntheticDto()),
    });
    const observeMissingTask = await createPinnedLocalWorkerStatus(
      { ...binding, taskPath: join(dir, 'missing-task.json') },
      { execute: missingTaskExec },
    );
    assert.equal(missingTaskCalls.length, 0);
    await rejectsGeneric(observeMissingTask());
    assert.equal(missingTaskCalls.length, 0); // refused before execute
    await assert.rejects(
      createPinnedLocalWorkerStatus({ ...binding, pythonSha256: 'ABCDEF' }, { execute }),
      TypeError,
    );
    await assert.rejects(
      createPinnedLocalWorkerStatus({ ...binding, entrySha256: '0'.repeat(63) + 'G' }, { execute }),
      TypeError,
    );
    await assert.rejects(
      createPinnedLocalWorkerStatus(binding, { execute: 'not-a-function' }),
      TypeError,
    );
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('binding objects with a custom prototype are rejected', async () => {
  const { dir, binding } = await createFixture();
  try {
    const { execute } = makeStubExec({ stdout: '{}' });

    class BindingLike {
      constructor(source) {
        this.schema = source.schema;
        this.pythonPath = source.pythonPath;
        this.pythonSha256 = source.pythonSha256;
        this.entryPath = source.entryPath;
        this.entrySha256 = source.entrySha256;
        this.taskPath = source.taskPath;
        this.taskSha256 = source.taskSha256;
        this.runtimePath = source.runtimePath;
        this.runtimeSha256 = source.runtimeSha256;
      }
    }
    await assert.rejects(createPinnedLocalWorkerStatus(new BindingLike(binding), { execute }), TypeError);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('relative, empty, control-character and overlong paths are rejected; absolute+normalize check is native', async () => {
  const { dir, binding } = await createFixture();
  try {
    const { execute } = makeStubExec({ stdout: '{}' });

    // Sanity: the fixture itself satisfies the native path predicates.
    assert.ok(isAbsolute(binding.pythonPath));
    assert.equal(normalize(binding.pythonPath), binding.pythonPath);

    // Relative path must be rejected outright — never resolved into acceptance.
    await assert.rejects(
      createPinnedLocalWorkerStatus({ ...binding, pythonPath: 'python.bin' }, { execute }),
      TypeError,
    );
    // Absolute but containing a '..' redirect component.
    await assert.rejects(
      createPinnedLocalWorkerStatus(
        { ...binding, entryPath: dir + '/../escape.py' },
        { execute },
      ),
      TypeError,
    );
    // Empty path.
    await assert.rejects(
      createPinnedLocalWorkerStatus({ ...binding, taskPath: '' }, { execute }),
      TypeError,
    );
    // Control characters.
    await assert.rejects(
      createPinnedLocalWorkerStatus({ ...binding, taskPath: join(dir, 'bad\tname.json') }, { execute }),
      TypeError,
    );
    // Overlong path.
    await assert.rejects(
      createPinnedLocalWorkerStatus({ ...binding, runtimePath: join(dir, 'x'.repeat(1100)) }, { execute }),
      TypeError,
    );
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('directory pinned path is refused regardless of symlink permission', async () => {
  const { dir, binding } = await createFixture();
  try {
    const { execute } = makeStubExec({ stdout: JSON.stringify(syntheticDto()) });
    await assert.rejects(
      createPinnedLocalWorkerStatus({ ...binding, entryPath: join(dir, 'nested') }, { execute }),
      (error) => error.message === GENERIC_MESSAGE,
    );
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('symlinked pinned file is refused', async (t) => {
  const { dir, files, binding } = await createFixture();
  try {
    const { execute } = makeStubExec({ stdout: JSON.stringify(syntheticDto()) });
    const symlinkPath = join(dir, 'python-link.bin');
    try {
      await symlink(files.pythonPath, symlinkPath);
    } catch (error) {
      if (error && (error.code === 'EPERM' || error.code === 'ENOTSUP' || error.code === 'EEXIST')) {
        t.skip('file symlink creation not permitted on this host (' + error.code + ')');
        return;
      }
      throw error;
    }
    await assert.rejects(
      createPinnedLocalWorkerStatus({ ...binding, pythonPath: symlinkPath }, { execute }),
      (error) => error.message === GENERIC_MESSAGE,
    );
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('junction parent redirects a pinned component and is refused', async (t) => {
  const { dir, binding } = await createFixture();
  let outside;
  try {
    const { execute } = makeStubExec({ stdout: JSON.stringify(syntheticDto()) });

    // Real target directory outside the selected tree, holding a valid pinned file.
    outside = await realpath(await mkdtemp(join(tmpdir(), 'lw-status-out-')));
    const redirected = join(dir, 'redirected');
    try {
      await symlink(outside, redirected, 'junction');
    } catch (error) {
      if (error && (error.code === 'EPERM' || error.code === 'ENOTSUP' || error.code === 'EEXIST')) {
        t.skip('junction creation not permitted on this host (' + error.code + ')');
        await rm(outside, { recursive: true, force: true });
        return;
      }
      throw error;
    }
    const targetFile = join(outside, 'entry.py');
    await writeFile(targetFile, 'PINNED-ENTRY-TWO');
    await assert.rejects(
      createPinnedLocalWorkerStatus({ ...binding, entryPath: join(redirected, 'entry.py') }, { execute }),
      (error) => error.message === GENERIC_MESSAGE,
    );
    await rm(outside, { recursive: true, force: true });
  } finally {
    if (outside) await rm(outside, { recursive: true, force: true });
    await rm(dir, { recursive: true, force: true });
  }
});

test('cancelled signal before observe prevents verification and execution', async () => {
  const { dir, binding } = await createFixture();
  try {
    const { execute, calls } = makeStubExec({ stdout: JSON.stringify(syntheticDto()) });
    const observe = await createPinnedLocalWorkerStatus(binding, { execute });
    const controller = new AbortController();
    controller.abort();
    await rejectsGeneric(observe({ signal: controller.signal }));
    assert.equal(calls.length, 0);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('execute failure, non-JSON and oversize stdout become generic sanitized failures', async () => {
  const { dir, binding } = await createFixture();
  try {
    const failingObserve = await createPinnedLocalWorkerStatus(binding, {
      execute: async () => {
        throw new Error('raw detail with path C:\\secret\\python.bin');
      },
    });
    await rejectsGeneric(failingObserve());

    const nonJson = await createPinnedLocalWorkerStatus(binding, {
      execute: async () => ({ stdout: 'this is not json' }),
    });
    await rejectsGeneric(nonJson());

    const oversize = await createPinnedLocalWorkerStatus(binding, {
      execute: async () => ({ stdout: JSON.stringify({ pad: 'x'.repeat(16384) }) }),
    });
    await rejectsGeneric(oversize());

    const noStdout = await createPinnedLocalWorkerStatus(binding, {
      execute: async () => ({ stdout: 42 }),
    });
    await rejectsGeneric(noStdout());
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('no caching: a second call reflects different stdout', async () => {
  const { dir, binding } = await createFixture();
  try {
    let payload = syntheticDto('HELD');
    const observe = await createPinnedLocalWorkerStatus(binding, {
      execute: async () => ({ stdout: JSON.stringify(payload) }),
    });
    assert.deepEqual(await observe(), syntheticDto('HELD'));
    payload = syntheticDto('INCOMPLETE');
    assert.deepEqual(await observe(), syntheticDto('INCOMPLETE'));
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('composition with createLocalWorkerObservation projects safely with unknown liveness', async () => {
  const { dir, binding } = await createFixture();
  try {
    const observe = await createPinnedLocalWorkerStatus(binding, {
      execute: async () => ({ stdout: JSON.stringify(syntheticDto('READY_FOR_REVIEW')) }),
    });
    const observation = createLocalWorkerObservation({ observe, timeoutMs: 8000 });
    const result = await observation.read();
    assert.equal(result.schema, 'onoes-relay-local-worker/v1');
    assert.equal(result.configured, true);
    assert.equal(result.available, true);
    assert.equal(result.taskId, 'demo-task');
    assert.equal(result.recordedStatus, 'READY_FOR_REVIEW');
    assert.equal(result.workerLiveness, 'UNKNOWN');
    assert.equal(result.retryAuthorized, false);
    assert.equal(result.automaticApply, false);
    assert.equal(result.functionalTestsVerified, false);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('missing report metadata: construction succeeds with 0 executes; observe refuses; restore exact bytes then read fresh DTO', async () => {
  const { dir, files, contents, binding } = await createFixture();
  try {
    // Remove BOTH optional report-metadata files before construction.
    const originalTaskBytes = await readFile(files.taskPath);
    const originalRuntimeBytes = await readFile(files.runtimePath);
    await rm(files.taskPath, { force: true });
    await rm(files.runtimePath, { force: true });

    const { execute, calls } = makeStubExec({ stdout: JSON.stringify(syntheticDto()) });
    // Valid code pins + missing metadata must still yield a working callback.
    const observe = await createPinnedLocalWorkerStatus(binding, { execute });
    assert.equal(calls.length, 0); // construction never reads metadata files

    // Explicit read refuses generically, before executing anything.
    await rejectsGeneric(observe());
    assert.equal(calls.length, 0); // no automatic recovery, no poll, no cache

    // Observation core sanitizes the refusal: configured true, available false, UNKNOWN.
    const observation = createLocalWorkerObservation({ observe, timeoutMs: 8000 });
    const unavailable = await observation.read();
    assert.equal(unavailable.schema, 'onoes-relay-local-worker/v1');
    assert.equal(unavailable.configured, true);
    assert.equal(unavailable.available, false);
    assert.equal(unavailable.workerLiveness, 'UNKNOWN');
    assert.equal(calls.length, 0); // still zero executes while metadata is missing

    // Restore the EXACT original metadata bytes, then an explicit read returns a fresh
    // valid DTO with exactly one execute.
    await writeFile(files.taskPath, originalTaskBytes);
    await writeFile(files.runtimePath, originalRuntimeBytes);
    const fresh = await observe();
    assert.deepEqual(fresh, syntheticDto());
    assert.equal(calls.length, 1); // one execute per explicit read — no caching

    // Metadata restored but a CODE pin mutated: observe still refuses BEFORE exec.
    await writeFile(files.pythonPath, 'CODE-PIN-MUTATED');
    await rejectsGeneric(observe());
    assert.equal(calls.length, 1); // refusal happened before any execute
    await writeFile(files.pythonPath, contents.pythonPath); // restore the code pin

    // And with the code pin restored, reads work again.
    await observe();
    assert.equal(calls.length, 2);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('missing or changed executable/entry code pin still refuses factory even when metadata is missing', async () => {
  const { dir, files, binding } = await createFixture();
  try {
    const { execute } = makeStubExec({ stdout: JSON.stringify(syntheticDto()) });

    // Drop both optional report-metadata files: startup isolation must NOT weaken code checks.
    await rm(files.taskPath, { force: true });
    await rm(files.runtimePath, { force: true });

    // Missing executable file.
    await rejectsGeneric(
      createPinnedLocalWorkerStatus({ ...binding, pythonPath: join(dir, 'no-python.bin') }, { execute }),
    );
    // Missing entry file.
    await rejectsGeneric(
      createPinnedLocalWorkerStatus({ ...binding, entryPath: join(dir, 'no-entry.py') }, { execute }),
    );
    // Changed executable content vs pinned digest.
    await writeFile(files.pythonPath, 'CHANGED-CODE-BYTES');
    await rejectsGeneric(createPinnedLocalWorkerStatus(binding, { execute }));
    await writeFile(files.pythonPath, 'PINNED-PYTHON-ONE'); // restore

    // Changed entry content vs pinned digest.
    await writeFile(files.entryPath, 'CHANGED-ENTRY-BYTES');
    await rejectsGeneric(createPinnedLocalWorkerStatus(binding, { execute }));
    await writeFile(files.entryPath, 'PINNED-ENTRY-TWO'); // restore
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});
