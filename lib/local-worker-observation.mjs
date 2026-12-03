// Read-only worker-observation boundary for a future Relay worker-result panel.
// Callback boundary + timeout + strict projection ONLY.
// No filesystem, child_process, network, CLI, caching, lease inspection or retries.

const OBSERVATION_SCHEMA = 'onoes-local-worker-observation/v1';
const RELAY_SCHEMA = 'onoes-relay-local-worker/v1';

const TASK_ID_RE = /^[a-z0-9][a-z0-9-]{0,95}$/;
const SAFE_PATH_SEGMENT_RE = /^[A-Za-z0-9_.-]+$/;

const RECORDED_STATUSES = new Set([
  'NO_RECORDED_RESULT',
  'INCOMPLETE',
  'HELD',
  'READY_FOR_REVIEW',
  'CHECKS_FAILED',
]);
const TERMINAL_STATUSES = new Set(['READY_FOR_REVIEW', 'CHECKS_FAILED']);
const TERMINAL_CHECKS = 'STATIC_AND_CONTENT_ONLY';

function isPlainObject(value) {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isValidSafeRelativePath(value) {
  if (typeof value !== 'string' || value.length === 0 || value.length > 256) {
    return false;
  }
  if (value.includes('\\') || value.includes(':')) {
    return false;
  }
  const segments = value.split('/');
  for (const segment of segments) {
    if (segment.length === 0) return false;
    if (segment === '.' || segment === '..') return false;
    if (!SAFE_PATH_SEGMENT_RE.test(segment)) return false;
  }
  return true;
}

function validateDto(value) {
  if (!isPlainObject(value)) return null;

  if (value.schema !== OBSERVATION_SCHEMA) return null;
  if (typeof value.taskId !== 'string' || !TASK_ID_RE.test(value.taskId)) return null;
  if (!RECORDED_STATUSES.has(value.recordedStatus)) return null;
  if (value.workerLiveness !== 'UNKNOWN') return null;
  if (value.retryAuthorized !== false) return null;
  if (value.automaticApply !== false) return null;
  if (value.functionalTestsVerified !== false) return null;
  if (typeof value.leasePresent !== 'boolean') return null;

  const terminal = TERMINAL_STATUSES.has(value.recordedStatus);
  const hasModelTasks = Object.prototype.hasOwnProperty.call(value, 'modelTasks');
  const hasChangedFiles = Object.prototype.hasOwnProperty.call(value, 'changedFiles');
  const hasChecks = Object.prototype.hasOwnProperty.call(value, 'checks');

  if (!terminal) {
    // Nonterminal observations must not carry any terminal evidence fields at all.
    if (hasModelTasks || hasChangedFiles || hasChecks) return null;
    return {
      taskId: value.taskId,
      recordedStatus: value.recordedStatus,
      leasePresent: value.leasePresent,
      terminal: false,
    };
  }

  if (!hasModelTasks || !hasChangedFiles || !hasChecks) return null;

  const modelTasks = value.modelTasks;
  if (!Number.isInteger(modelTasks) || modelTasks < 1 || modelTasks > 2) return null;

  if (!Array.isArray(value.changedFiles) || value.changedFiles.length < 0 || value.changedFiles.length > 4) {
    return null;
  }
  const seen = new Set();
  for (const entry of value.changedFiles) {
    if (!isValidSafeRelativePath(entry)) return null;
    if (seen.has(entry)) return null;
    seen.add(entry);
  }

  if (value.checks !== TERMINAL_CHECKS) return null;

  return {
    taskId: value.taskId,
    recordedStatus: value.recordedStatus,
    leasePresent: value.leasePresent,
    terminal: true,
    modelTasks,
    changedFiles: value.changedFiles.slice(),
    checks: value.checks,
  };
}

function unavailableResult(configured) {
  const out = {
    schema: RELAY_SCHEMA,
    configured,
    available: false,
    workerLiveness: 'UNKNOWN',
    retryAuthorized: false,
    automaticApply: false,
    functionalTestsVerified: false,
  };
  return out;
}

function projectAvailable(dto) {
  const out = {
    schema: RELAY_SCHEMA,
    configured: true,
    available: true,
    source: 'local_worker_record',
    taskId: dto.taskId,
    recordedStatus: dto.recordedStatus,
    workerLiveness: 'UNKNOWN',
    retryAuthorized: false,
    automaticApply: false,
    functionalTestsVerified: false,
    leasePresent: dto.leasePresent,
  };
  if (dto.terminal) {
    out.modelTasks = dto.modelTasks;
    out.changedFiles = dto.changedFiles.slice();
    out.checks = dto.checks;
  }
  return out;
}

export function createLocalWorkerObservation({ observe = null, timeoutMs = 8000 } = {}) {
  if (!(Number.isInteger(timeoutMs) && timeoutMs >= 1 && timeoutMs <= 30000)) {
    throw new Error('invalid worker observation configuration');
  }
  if (observe !== null && typeof observe !== 'function') {
    throw new Error('invalid worker observation configuration');
  }

  async function read() {
    if (observe === null) {
      return unavailableResult(false);
    }

    const controller = new AbortController();
    const signal = controller.signal;

    // Synchronous callback throws are sanitized here; at most one callback call per read.
    let callbackPromise;
    try {
      callbackPromise = Promise.resolve(observe({ signal }));
    } catch (syncError) {
      void syncError;
      if (!signal.aborted) {
        controller.abort();
      }
      return unavailableResult(true);
    }

    // Promise.race-equivalent with AbortController: settle once, clear the timer,
    // then abort only this read's own callback signal. Late settlement is ignored.
    const outcome = await new Promise((resolve) => {
      let settled = false;
      let timer = null;

      const finish = (kind, value) => {
        if (settled) return;
        settled = true;
        if (timer !== null) {
          clearTimeout(timer);
          timer = null;
        }
        if (!signal.aborted) {
          controller.abort();
        }
        resolve({ kind, value });
      };

      timer = setTimeout(() => finish('timeout', null), timeoutMs);

      callbackPromise.then(
        (value) => {
          if (settled) return;
          // Success: settle first, then clear the timer WITHOUT aborting the signal.
          settled = true;
          if (timer !== null) {
            clearTimeout(timer);
            timer = null;
          }
          resolve({ kind: 'value', value });
        },
        () => finish('rejected', null),
      );
    });

    if (outcome.kind !== 'value') {
      // Rejection, timeout or sync-throw path: sanitized unavailable, no raw details.
      return unavailableResult(true);
    }

    const dto = validateDto(outcome.value);
    if (dto === null) {
      return unavailableResult(true);
    }
    return projectAvailable(dto);
  }

  return { read };
}
