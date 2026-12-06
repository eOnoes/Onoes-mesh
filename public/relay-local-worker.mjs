// Read-only native-dialog "Local coder report" panel.
// No server/menu/storage/dispatch wiring, no worker implementation, no live-activity claim.

const SCHEMA = 'onoes-relay-local-worker/v1';
const TASK_ID_RE = /^[a-z0-9][a-z0-9-]{0,95}$/;
const PATH_SEGMENT_RE = /^[A-Za-z0-9_.-]+$/;

const STATUS_LABELS = Object.freeze({
  NO_RECORDED_RESULT: 'No saved result',
  INCOMPLETE: 'Report incomplete',
  HELD: 'Needs supervisor check',
  READY_FOR_REVIEW: 'Ready for review',
  CHECKS_FAILED: 'Checks failed',
});

const TERMINAL_STATUSES = Object.freeze(['READY_FOR_REVIEW', 'CHECKS_FAILED']);

const GENERIC_FAILURE = "Couldn't read the latest worker report. Refresh to try again.";
const NOT_CONNECTED = 'Local worker reports are not connected yet.';
const GENERIC_UNAVAILABLE = 'No local worker report is available right now.';
const WORKER_ACTIVITY = 'Worker activity: not verified.';
const READING_NOTE = 'Reading saved worker report\u2026';

function isPlainObject(v) {
  return typeof v === 'object' && v !== null && !Array.isArray(v);
}

function isNonEmptyString(v) {
  return typeof v === 'string' && v.length > 0;
}

function isBoolean(v) {
  return typeof v === 'boolean';
}

function isInteger(v) {
  return typeof v === 'number' && Number.isInteger(v);
}

function isSafeRelativePath(v) {
  if (typeof v !== 'string' || v.length < 1 || v.length > 256) return false;
  // Reject control characters, colons and backslashes outright.
  for (let i = 0; i < v.length; i += 1) {
    const c = v.charCodeAt(i);
    if (c < 32 || c === 127) return false;
  }
  if (v.includes(':') || v.includes('\\')) return false;
  const segments = v.split('/');
  for (const segment of segments) {
    if (segment === '' || segment === '.' || segment === '..') return false;
    if (!PATH_SEGMENT_RE.test(segment)) return false;
  }
  return true;
}

function validateDto(data) {
  if (!isPlainObject(data)) return null;
  if (data.schema !== SCHEMA) return null;
  if (!isBoolean(data.configured) || !isBoolean(data.available)) return null;
  if (data.workerLiveness !== 'UNKNOWN') return null;
  if (data.retryAuthorized !== false) return null;
  if (data.automaticApply !== false) return null;
  if (data.functionalTestsVerified !== false) return null;

  if (data.configured !== true || data.available !== true) {
    // Only the configured:false + available:false shape is meaningful here.
    if (data.configured === false && data.available === false) {
      return { kind: 'not-connected' };
    }
    if (data.configured === true && data.available === false) {
      return { kind: 'unavailable' };
    }
    return null; // configured:false + available:true is invalid.
  }

  if (data.source !== 'local_worker_record') return null;
  if (!isNonEmptyString(data.taskId) || !TASK_ID_RE.test(data.taskId)) return null;
  if (!isBoolean(data.leasePresent)) return null; // validated but never displayed
  const recordedStatus = data.recordedStatus;
  if (!Object.prototype.hasOwnProperty.call(STATUS_LABELS, recordedStatus)) return null;

  const isTerminal = TERMINAL_STATUSES.includes(recordedStatus);
  if (isTerminal) {
    if (!isInteger(data.modelTasks) || data.modelTasks < 1 || data.modelTasks > 2) return null;
    if (!Array.isArray(data.changedFiles) || data.changedFiles.length > 4) return null;
    const seen = new Set();
    for (const f of data.changedFiles) {
      if (!isSafeRelativePath(f) || seen.has(f)) return null;
      seen.add(f);
    }
    if (data.checks !== 'STATIC_AND_CONTENT_ONLY') return null;
    return { kind: 'report', report: { taskId: data.taskId, status: recordedStatus, modelTasks: data.modelTasks, changedFiles: data.changedFiles } };
  }

  // Nonterminal statuses must not carry terminal-only fields.
  if (data.modelTasks !== undefined || data.changedFiles !== undefined || data.checks !== undefined) return null;
  return { kind: 'report', report: { taskId: data.taskId, status: recordedStatus } };
}

export function createRelayLocalWorker({ root, button, request, document = globalThis.document, timeoutMs = 8000 } = {}) {
  const noop = () => {};
  if (!root || typeof root.addEventListener !== 'function' || typeof root.append !== 'function') {
    return { setAvailable: noop, clear: noop, refresh: noop };
  }
  if (!button || typeof button.addEventListener !== 'function') {
    return { setAvailable: noop, clear: noop, refresh: noop };
  }
  if (typeof request !== 'function') {
    return { setAvailable: noop, clear: noop, refresh: noop };
  }
  if (!isInteger(timeoutMs) || timeoutMs < 1 || timeoutMs > 30000) {
    return { setAvailable: noop, clear: noop, refresh: noop };
  }

  const doc = document;
  const canBuild = doc && typeof doc.createElement === 'function';

  // Internal state
  let available = false;
  let paused = false;
  let busy = false;
  let epoch = 0;        // bumped by every read AND by every cancel/close/clear/pause
  let readToken = 0;    // distinct token per read; settles only if still current
  let controller = null;
  let timer = null;
  let dialogOpen = root.open === true;

  // DOM scaffold (built with createElement/textContent only; never innerHTML).
  let heading = null;
  let closeBtn = null;
  let refreshBtn = null;
  let noteEl = null;
  let bodyEl = null;

  if (canBuild) {
    heading = doc.createElement('h2');
    heading.textContent = 'Local coder report';

    closeBtn = doc.createElement('button');
    closeBtn.type = 'button';
    closeBtn.textContent = 'Back to chat';
    closeBtn.disabled = false; // Back is always usable

    refreshBtn = doc.createElement('button');
    refreshBtn.type = 'button';
    refreshBtn.textContent = 'Refresh report';

    // The toolbar class belongs on the TOOLBAR div, never on the root dialog.
    const toolbar = doc.createElement('div');
    toolbar.classList.add('workroom-sheet-toolbar');
    toolbar.append(closeBtn, refreshBtn);

    noteEl = doc.createElement('p');
    noteEl.setAttribute('role', 'status');

    bodyEl = doc.createElement('div');

    root.append(heading, toolbar, noteEl, bodyEl);

    closeBtn.addEventListener('click', () => {
      if (typeof root.close === 'function') root.close();
    });
    refreshBtn.addEventListener('click', () => {
      readOnce();
    });
    // Close via Back/Escape (native close event) cancels and erases,
    // but leaves availability intact so reopening works.
    root.addEventListener('close', () => {
      dialogOpen = false;
      cancelRead();
      eraseReport();
      controls();
    });
  }

  // Centralized control sync. Never touches Back: always enabled.
  function controls() {
    if (button) {
      try {
        button.textContent = 'Local coder';
      } catch { /* optional */ }
      button.disabled = !available || paused;
    }
    if (refreshBtn) {
      refreshBtn.disabled = !available || paused || busy || !isDialogOpen();
    }
  }

  function openDialog() {
    if (typeof root.showModal === 'function') {
      try { root.showModal(); } catch { /* dialog already open */ }
    }
    if (root.open === true) dialogOpen = true;
  }

  function isDialogOpen() {
    if (typeof root.showModal !== 'function') return false;
    return root.open === true || dialogOpen;
  }

  if (typeof button.addEventListener === 'function') {
    button.addEventListener('click', () => {
      if (!available || paused || busy) return;
      openDialog();
      controls();
      readOnce();
    });
  }

  function setNote(text) {
    if (noteEl) noteEl.textContent = text;
  }

  function setBodyEmpty() {
    if (bodyEl && typeof bodyEl.replaceChildren === 'function') bodyEl.replaceChildren();
  }

  function renderReport(report) {
    if (!canBuild || !bodyEl) return;
    setBodyEmpty();

    const taskLine = doc.createElement('p');
    taskLine.textContent = `Task: ${report.taskId}`;
    if (taskLine.style) taskLine.style.whiteSpace = 'pre-wrap';

    const statusLine = doc.createElement('p');
    statusLine.textContent = `Saved status: ${STATUS_LABELS[report.status]}`;
    if (statusLine.style) statusLine.style.whiteSpace = 'pre-wrap';

    const activityLine = doc.createElement('code');
    activityLine.textContent = WORKER_ACTIVITY;
    if (activityLine.style) {
      activityLine.style.whiteSpace = 'pre-wrap';
      activityLine.style.wordBreak = 'break-word';
    }

    bodyEl.append(taskLine, statusLine, activityLine);

    if (TERMINAL_STATUSES.includes(report.status)) {
      const attemptsLine = doc.createElement('p');
      attemptsLine.textContent = `${report.modelTasks} recorded model attempt(s).`;
      if (attemptsLine.style) attemptsLine.style.whiteSpace = 'pre-wrap';

      const details = doc.createElement('details');
      const summary = doc.createElement('summary');
      summary.textContent = 'Changed files (reported)';
      details.append(summary);

      if (report.changedFiles.length === 0) {
        const none = doc.createElement('p');
        none.textContent = 'No changed files recorded.';
        if (none.style) none.style.whiteSpace = 'pre-wrap';
        details.append(none);
      } else {
        for (const f of report.changedFiles) {
          const line = doc.createElement('p');
          line.textContent = f;
          if (line.style) {
            line.style.whiteSpace = 'pre-wrap';
            line.style.wordBreak = 'break-word';
          }
          details.append(line);
        }
      }

      const reviewLine = doc.createElement('p');
      reviewLine.textContent = 'Saved file checks need independent Nims review.';
      if (reviewLine.style) reviewLine.style.whiteSpace = 'pre-wrap';

      const scopeLine = doc.createElement('p');
      scopeLine.textContent = 'This view does not start/retry work.';
      if (scopeLine.style) scopeLine.style.whiteSpace = 'pre-wrap';

      bodyEl.append(attemptsLine, details, reviewLine, scopeLine);
    } else {
      const scopeLine = doc.createElement('p');
      scopeLine.textContent = 'This view does not start/retry work.';
      if (scopeLine.style) scopeLine.style.whiteSpace = 'pre-wrap';
      bodyEl.append(scopeLine);
    }
  }

  function eraseReport() {
    setBodyEmpty();
    if (available && !paused) {
      setNote(GENERIC_UNAVAILABLE);
    } else if (paused) {
      setNote(GENERIC_UNAVAILABLE);
    } else {
      setNote(NOT_CONNECTED);
    }
  }

  // Cancel only OUR own timer/controller and invalidate any in-flight read.
  function cancelRead() {
    epoch += 1;
    readToken += 1;
    if (timer !== null) {
      clearTimeout(timer);
      timer = null;
    }
    if (controller) {
      try { controller.abort(); } catch { /* ignore */ }
      controller = null;
    }
    busy = false;
  }

  function readOnce() {
    if (!available || paused || busy) return;
    if (!isDialogOpen()) return;
    // Distinct token per read: success, rejection and timeout handlers must
    // all ignore a read that timed out, was aborted, or was closed/cleared/paused.
    const myToken = readToken + 1;
    readToken = myToken;
    const myEpoch = epoch;
    busy = true;
    setNote(READING_NOTE);
    setBodyEmpty();
    controls();

    const ctrl = new AbortController();
    controller = ctrl;
    const timerId = setTimeout(() => {
      // Settle only this read's own timer, and only if nothing superseded it.
      if (timer === timerId) timer = null;
      if (myToken !== readToken || myEpoch !== epoch) return;
      readToken += 1; // Invalidate even before a newer read starts.
      try { ctrl.abort(); } catch { /* ignore */ }
      if (controller === ctrl) controller = null;
      busy = false;
      setNote(GENERIC_FAILURE);
      setBodyEmpty();
      controls();
    }, timeoutMs);
    timer = timerId;

    let p;
    try {
      p = Promise.resolve(request('/api/relay/local-worker', { method: 'GET', signal: ctrl.signal }));
    } catch {
      if (myToken !== readToken || myEpoch !== epoch) return;
      if (timer === timerId) { clearTimeout(timer); timer = null; }
      if (controller === ctrl) controller = null;
      busy = false;
      setNote(GENERIC_FAILURE);
      setBodyEmpty();
      controls();
      return;
    }

    p.then((data) => {
      // Timed-out/aborted/closed/cleared/paused reads never settle UI state.
      if (myToken !== readToken || myEpoch !== epoch) return;
      if (timer === timerId) { clearTimeout(timer); timer = null; }
      if (controller === ctrl) controller = null;
      busy = false;
      const parsed = validateDto(data);
      if (!parsed) {
        setNote(GENERIC_FAILURE);
        setBodyEmpty();
        controls();
        return;
      }
      if (parsed.kind === 'not-connected') {
        setNote(NOT_CONNECTED);
        setBodyEmpty();
        controls();
        return;
      }
      if (parsed.kind === 'unavailable') {
        setNote(GENERIC_UNAVAILABLE);
        setBodyEmpty();
        controls();
        return;
      }
      setNote('');
      renderReport(parsed.report);
      controls();
    }, () => {
      if (myToken !== readToken || myEpoch !== epoch) return;
      if (timer === timerId) { clearTimeout(timer); timer = null; }
      if (controller === ctrl) controller = null;
      busy = false;
      setNote(GENERIC_FAILURE);
      setBodyEmpty();
      controls();
    });
  }

  function setAvailable(value, isPaused = false) {
    const v = value === true;
    const p = isPaused === true;
    if (!v) {
      // Lost access: disable until restored.
      available = false;
      paused = false;
      cancelRead();
      eraseReport();
      if (typeof root.close === 'function') {
        try { root.close(); } catch { /* already closed */ }
      }
      dialogOpen = false;
      controls();
      return;
    }
    available = true;
    if (p) {
      // Pause: cancel/erase in-flight work; Back stays usable; no auto-read.
      paused = true;
      cancelRead();
      eraseReport();
      controls();
    } else {
      // Resume: never auto-read; controls become usable again.
      paused = false;
      controls();
    }
  }

  function clear() {
    available = false;
    paused = false;
    cancelRead();
    eraseReport();
    if (typeof root.close === 'function') {
      try { root.close(); } catch { /* already closed */ }
    }
    dialogOpen = false;
    controls();
  }

  function refresh() {
    if (!available || paused || busy) return;
    if (!isDialogOpen()) return;
    readOnce();
  }

  controls();
  eraseReport();

  return { setAvailable, clear, refresh };
}
