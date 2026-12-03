// Pinned, read-only native status callback adapter for the local worker.
// Trusted OWNER-only binding. Verifies the 2 CODE pins (executable + entry: lstat +
// SHA-256 + realpath) on factory creation, and ALL 4 pinned regular files before EVERY
// explicit observe, then invokes the FIXED status CLI once. Optional saved-report
// metadata (task/runtime) is never read, stat'ed or resolved at construction, so
// missing/changed metadata cannot block startup; it is refused at the next explicit read.
// No launcher/runtime activation, no polling, caching, retries, default selection or
// mutable task pointer. Node builtins only. DTO validation belongs to the existing
// observation core (lib/local-worker-observation.mjs) — not duplicated here.

import { createHash } from 'node:crypto';
import { execFile } from 'node:child_process';
import { lstat, readFile, realpath } from 'node:fs/promises';
import { isAbsolute, normalize } from 'node:path';
import { promisify } from 'node:util';

const BINDING_SCHEMA = 'onoes-local-worker-status-binding/v1';
const GENERIC_ERROR = 'Local worker status could not be verified.';

const MAX_PATH_LENGTH = 1024;
const MAX_OUTPUT_BYTES = 16384;
const EXEC_TIMEOUT_MS = 7000;

const SHA256_HEX_RE = /^[0-9a-f]{64}$/;

const execFileAsync = promisify(execFile);

function defaultExecute(command, args, options) {
  // No shell, no process.env config. execFile honors options.signal, options.timeout,
  // options.maxBuffer and options.windowsHide directly.
  return execFileAsync(command, args, options);
}

function isPlainObject(value) {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    return false;
  }
  // A plain data object only: reject class instances and anything with a custom prototype.
  const proto = Object.getPrototypeOf(value);
  return proto === Object.prototype || proto === null;
}

function isValidNativeAbsolutePath(value) {
  if (typeof value !== 'string' || value.length === 0 || value.length > MAX_PATH_LENGTH) {
    return false;
  }
  if (value.includes('\0')) return false;
  // Reject any control characters (NUL, newline, carriage return, etc.).
  for (let i = 0; i < value.length; i += 1) {
    const code = value.charCodeAt(i);
    if (code <= 0x1f || code === 0x7f) return false;
  }
  // Native absolute check (Windows drive/UNC and POSIX) via node:path.
  if (!isAbsolute(value)) return false;
  // Reject relative components ('.', '..') so a normalized path can never escape upward.
  for (const segment of value.split(/[\\/]/)) {
    if (segment === '.' || segment === '..') return false;
  }
  return true;
}

function pathsEquivalent(actualRealpath, selectedPath) {
  // Compare fs.realpath output against the NATIVELY normalized selected path.
  // Case-insensitive ONLY on Windows; never case-fold elsewhere.
  const normalizedSelected = normalize(selectedPath);
  if (actualRealpath === normalizedSelected) return true;
  if (process.platform === 'win32') {
    return actualRealpath.toLowerCase() === normalizedSelected.toLowerCase();
  }
  return false;
}

function validateBindingShape(binding) {
  if (!isPlainObject(binding)) {
    throw new TypeError('invalid local worker status binding');
  }

  const expectedKeys = [
    'schema',
    'pythonPath',
    'pythonSha256',
    'entryPath',
    'entrySha256',
    'taskPath',
    'taskSha256',
    'runtimePath',
    'runtimeSha256',
  ];
  const own = Object.keys(binding);
  if (own.length !== expectedKeys.length) {
    throw new TypeError('invalid local worker status binding');
  }
  for (const key of expectedKeys) {
    if (!Object.prototype.hasOwnProperty.call(binding, key)) {
      throw new TypeError('invalid local worker status binding');
    }
  }
  if (binding.schema !== BINDING_SCHEMA) {
    throw new TypeError('invalid local worker status binding schema');
  }

  for (const key of ['pythonPath', 'entryPath', 'taskPath', 'runtimePath']) {
    if (!isValidNativeAbsolutePath(binding[key])) {
      throw new TypeError('invalid local worker status binding path');
    }
  }
  for (const key of ['pythonSha256', 'entrySha256', 'taskSha256', 'runtimeSha256']) {
    if (typeof binding[key] !== 'string' || !SHA256_HEX_RE.test(binding[key])) {
      throw new TypeError('invalid local worker status binding digest');
    }
  }
}

async function verifyPinnedFile(pathValue, expectedSha256) {
  let stats;
  try {
    stats = await lstat(pathValue);
  } catch (error) {
    void error;
    throw new Error(GENERIC_ERROR);
  }
  // lstat (not stat): symlinks surface as symlinks, never as regular files.
  if (stats.isSymbolicLink() || !stats.isFile()) {
    throw new Error(GENERIC_ERROR);
  }

  let realpathValue;
  try {
    realpathValue = await realpath(pathValue);
  } catch (error) {
    void error;
    throw new Error(GENERIC_ERROR);
  }
  // Any redirected component (symlink/junction/8.3 alias) makes realpath differ from the
  // normalized selected path: refuse. Never resolve a relative path into acceptance.
  if (!pathsEquivalent(realpathValue, pathValue)) {
    throw new Error(GENERIC_ERROR);
  }

  let content;
  try {
    content = await readFile(pathValue);
  } catch (error) {
    void error;
    throw new Error(GENERIC_ERROR);
  }
  const digest = createHash('sha256').update(content).digest('hex');
  if (digest !== expectedSha256) {
    throw new Error(GENERIC_ERROR);
  }
}

async function verifyAllPinned(snapshot) {
  // All 4 pins — the 2 code pins plus the optional task/runtime report-metadata pins —
  // verified as canonical regular files with exact digests before every explicit read.
  await verifyPinnedFile(snapshot.pythonPath, snapshot.pythonSha256);
  await verifyPinnedFile(snapshot.entryPath, snapshot.entrySha256);
  await verifyPinnedFile(snapshot.taskPath, snapshot.taskSha256);
  await verifyPinnedFile(snapshot.runtimePath, snapshot.runtimeSha256);
}

function parseStdout(result) {
  if (!isPlainObject(result)) {
    throw new Error(GENERIC_ERROR);
  }
  const { stdout } = result;
  if (typeof stdout !== 'string') {
    throw new Error(GENERIC_ERROR);
  }
  if (Buffer.byteLength(stdout, 'utf8') > MAX_OUTPUT_BYTES) {
    throw new Error(GENERIC_ERROR);
  }
  let parsed;
  try {
    parsed = JSON.parse(stdout);
  } catch (error) {
    void error;
    throw new Error(GENERIC_ERROR);
  }
  return parsed;
}

export async function createPinnedLocalWorkerStatus(binding, { execute = defaultExecute } = {}) {
  if (typeof execute !== 'function') {
    throw new TypeError('invalid execute seam');
  }

  validateBindingShape(binding);

  // Snapshot the validated strings so later mutation of the caller's binding object
  // cannot alter what this adapter verifies or invokes.
  const snapshot = Object.freeze({
    schema: binding.schema,
    pythonPath: String(binding.pythonPath),
    pythonSha256: String(binding.pythonSha256),
    entryPath: String(binding.entryPath),
    entrySha256: String(binding.entrySha256),
    taskPath: String(binding.taskPath),
    taskSha256: String(binding.taskSha256),
    runtimePath: String(binding.runtimePath),
    runtimeSha256: String(binding.runtimeSha256),
  });

  // Creation-time verification: code pins only (executable + entry) — zero subprocesses,
  // filesystem checks only. Optional task/runtime report metadata is deliberately NOT
  // read, stat'ed or resolved here: missing/changed/redirected metadata must not prevent
  // startup. The unchanged verifyAllPinned(snapshot) below refuses it before every read.
  await verifyPinnedFile(snapshot.pythonPath, snapshot.pythonSha256);
  await verifyPinnedFile(snapshot.entryPath, snapshot.entrySha256);

  const command = snapshot.pythonPath;
  const args = Object.freeze([
    '-X',
    'utf8',
    '-I',
    '-B',
    snapshot.entryPath,
    'status',
    '--task',
    snapshot.taskPath,
    '--runtime',
    snapshot.runtimePath,
    '--runtime-sha256',
    snapshot.runtimeSha256,
  ]);

  return async function observe({ signal } = {}) {
    if (signal !== undefined && signal !== null && typeof signal.aborted !== 'boolean') {
      throw new Error(GENERIC_ERROR);
    }
    if (signal && signal.aborted) {
      throw new Error(GENERIC_ERROR);
    }

    // Recheck ALL 4 pins (code + optional report metadata) before each explicit read;
    // a cancelled verification cannot execute.
    await verifyAllPinned(snapshot);

    if (signal && signal.aborted) {
      throw new Error(GENERIC_ERROR);
    }

    const options = Object.freeze({
      encoding: 'utf8',
      windowsHide: true,
      timeout: EXEC_TIMEOUT_MS,
      maxBuffer: MAX_OUTPUT_BYTES,
      signal: signal ?? undefined,
    });

    let result;
    try {
      result = await execute(command, args, options);
    } catch (error) {
      void error; // Never leak raw errors, paths, outputs or commands.
      throw new Error(GENERIC_ERROR);
    }

    return parseStdout(result);
  };
}
