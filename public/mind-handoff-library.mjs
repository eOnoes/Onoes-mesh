import { handoffSummary } from './mind-handoff-summary.mjs';

export function matchesSource(summary) {
  const parts = summary.handoffId.split('/');
  if (parts.length !== 3 || parts[0] !== summary.author || parts[1] !== summary.projectId || !parts[2]) return false;
  const expected = 'handoff:' + summary.handoffId + '@' + summary.documentRevision;
  return summary.provenance.some(p => p.type === 'agent_handoff' && p.ref === expected);
}

export function conflictingHandoffIds(summaries) {
  const seen = new Set();
  const conflicts = new Set();
  for (const summary of summaries) {
    if (!summary.sourceMatched) continue;
    if (seen.has(summary.handoffId)) conflicts.add(summary.handoffId);
    seen.add(summary.handoffId);
  }
  return conflicts;
}

// Copy only verified identifiers or their search terms. Claims, instructions and source text stay in Mind.
function searchWords(summary) {
  const parts = summary.handoffId.split('/');
  return summary.sourceMatched && parts.every(part => /^[a-z0-9][a-z0-9_-]*$/.test(part))
    ? parts.join(' ') : null;
}

export function createHandoffLibrary({ root, request, doc = globalThis.document, beginSnapshot,
  copyText = text => globalThis.navigator.clipboard.writeText(text) }) {
  if (!root) {
    return { setAvailable() {}, clear() {} };
  }

  const MAX_ROWS = 160;
  const PAGE_SIZE = 8;
  const ID_RE = /^[A-Za-z0-9][A-Za-z0-9_.:\/-]{0,255}$/;

  let available = false;
  let busy = false;
  let epoch = 0;
  let cursor = null;
  let loadedSummaries = [];
  let rawCount = 0;
  let listVersion = 0;
  let rawIds = new Set();
  let malformedCount = 0;

  const section = doc.createElement('section');
  section.classList.add('box', 'section-gap');

  const heading = doc.createElement('h2');
  heading.textContent = 'Shared handoff library';
  section.appendChild(heading);

  const description = doc.createElement('p');
  description.textContent = 'Deliberately shared handoffs only. Agent-private memory is excluded.';
  section.appendChild(description);

  const statusP = doc.createElement('p');
  statusP.setAttribute('role', 'status');
  statusP.textContent = 'Connect to browse shared handoffs.';
  section.appendChild(statusP);

  const loadBtn = doc.createElement('button');
  loadBtn.type = 'button';
  loadBtn.textContent = 'Load shared handoffs';
  loadBtn.disabled = true;
  section.appendChild(loadBtn);

  const searchLabel = doc.createElement('label');
  searchLabel.textContent = 'Filter loaded handoffs';
  const searchInput = doc.createElement('input');
  searchInput.type = 'search';
  searchInput.placeholder = 'Author, project or next action';
  searchInput.disabled = true;
  searchLabel.appendChild(searchInput);
  section.appendChild(searchLabel);

  const list = doc.createElement('ul');
  section.appendChild(list);

  const moreBtn = doc.createElement('button');
  moreBtn.type = 'button';
  moreBtn.textContent = 'Load more handoffs';
  moreBtn.disabled = true;
  moreBtn.hidden = true;
  section.appendChild(moreBtn);

  const detail = doc.createElement('article');
  detail.hidden = true;
  section.appendChild(detail);

  root.appendChild(section);

  function setStatus(text) {
    statusP.textContent = text;
  }

  function syncControls() {
    const disabled = !available || busy;
    loadBtn.disabled = disabled;
    searchInput.disabled = !available || busy;
    moreBtn.disabled = disabled;
    moreBtn.hidden = !available || busy || !cursor || rawCount >= MAX_ROWS;
  }

  function clearState(keepFilter = false) {
    epoch++;
    cursor = null;
    loadedSummaries = [];
    rawCount = 0;
    rawIds = new Set();
    malformedCount = 0;
    busy = false;
    replaceChildren(detail);
    detail.hidden = true;
    renderList('');
    if (!keepFilter) searchInput.value = '';
  }

  function replaceChildren(el) {
    while (el.firstChild) el.removeChild(el.firstChild);
  }

  function renderList(filter) {
    const version = ++listVersion;
    replaceChildren(list);
    // Check the whole loaded snapshot before filtering. A later page may
    // conflict with a detail already open, even if the filter hides that page.
    const conflicts = conflictingHandoffIds(loadedSummaries);
    if (conflicts.has(detail.firstChild?.textContent)) {
      replaceChildren(detail);
      detail.hidden = true;
    }
    for (const id of conflicts) {
      const notice = doc.createElement('li');
      notice.textContent = 'Conflicting records for ' + id + '. Reload before using this handoff.';
      notice.style.overflowWrap = 'anywhere';
      list.appendChild(notice);
    }

    const visible = loadedSummaries.filter(s => !conflicts.has(s.handoffId));
    const lower = filter.toLowerCase();
    const filtered = lower
      ? visible.filter(s =>
          (s.author && s.author.toLowerCase().includes(lower)) ||
          (s.projectId && s.projectId.toLowerCase().includes(lower)) ||
          (s.nextAction && s.nextAction.toLowerCase().includes(lower)) ||
          (s.handoffId && s.handoffId.toLowerCase().includes(lower)))
      : visible;

    if (filtered.length === 0 && visible.length > 0) {
      const li = doc.createElement('li');
      li.textContent = 'No matching loaded handoffs.';
      list.appendChild(li);
      return;
    }

    for (const summary of filtered) {
      const li = doc.createElement('li');
      const btn = doc.createElement('button');
      btn.type = 'button';
      btn.textContent = summary.author + ' \u00b7 ' + summary.projectId + ' \u00b7 revision ' + summary.documentRevision;
      if (!summary.sourceMatched) btn.textContent += ' · source unconfirmed';
      btn.style.whiteSpace = 'normal';
      btn.style.overflowWrap = 'anywhere';
      btn.style.maxWidth = '100%';
      const id = doc.createElement('span');
      id.style.display = 'block';
      id.textContent = summary.handoffId;
      btn.appendChild(id);
      btn.addEventListener('click', () => {
        if (available && !busy && version === listVersion) openDetail(summary);
      });
      li.appendChild(btn);
      list.appendChild(li);
    }
  }

  function openDetail(summary) {
    replaceChildren(detail);
    detail.hidden = false;

    const h3 = doc.createElement('h3');
    h3.textContent = summary.handoffId;
    detail.style.overflowWrap = 'anywhere';
    detail.appendChild(h3);

    function addPara(label, value) {
      const p = doc.createElement('p');
      p.textContent = label + ': ' + (value || 'Not recorded');
      detail.appendChild(p);
    }

    addPara('Author', summary.author);
    addPara('Project', summary.projectId);
    addPara('Document revision', summary.documentRevision);
    addPara('Record revision', summary.recordRevision);
    addPara('Updated at', summary.updatedAt);

    const naHeading = doc.createElement('h4');
    naHeading.textContent = 'Next action';
    detail.appendChild(naHeading);
    const naP = doc.createElement('p');
    naP.textContent = summary.nextAction || 'Source unconfirmed. Next step withheld until the source matches this handoff and revision.';
    naP.style.whiteSpace = 'pre-wrap';
    naP.style.overflowWrap = 'anywhere';
    detail.appendChild(naP);

    const words = searchWords(summary);
    if (words) {
      const terms = doc.createElement('p');
      terms.style.userSelect = 'all';
      terms.textContent = words;
      const actions = doc.createElement('div');
      Object.assign(actions.style, { display: 'flex', flexWrap: 'wrap', gap: '0.5rem' });
      const feedback = doc.createElement('p');
      feedback.setAttribute('role', 'status');
      const buttons = [];
      function addCopy(label, value) {
        const copy = doc.createElement('button');
        copy.type = 'button';
        copy.textContent = 'Copy ' + label;
        copy.addEventListener('click', async () => {
          if (!available || detail.firstChild !== h3 || copy.disabled) return;
          for (const button of buttons) button.disabled = true;
          try {
            await copyText(value);
            feedback.textContent = 'Copied. Paste the ' + label + ' into your chat when ready.';
          } catch {
            feedback.textContent = 'Select the ' + label + ' above and copy manually.';
          } finally {
            for (const button of buttons) button.disabled = false;
          }
        });
        buttons.push(copy);
        actions.appendChild(copy);
      }
      feedback.textContent = 'Ask your agent to search shared Mind for these words.';
      if (summary.handoffId.length <= 128 && /^[a-z]/.test(summary.author)
          && summary.author.length <= 48 && summary.projectId.length <= 96) {
        h3.style.userSelect = 'all';
        addCopy('handoff ID', summary.handoffId);
        feedback.textContent = 'Use the ID for exact lookup with Echo or Deep. Use search words with Cyony.';
      }
      addCopy('search words', words);
      detail.append(terms, actions, feedback);
    }

    const provHeading = doc.createElement('h4');
    provHeading.textContent = 'Provenance';
    detail.appendChild(provHeading);
    if (Array.isArray(summary.provenance)) {
      for (const prov of summary.provenance) {
        const p = doc.createElement('p');
        p.textContent = (prov.type || '') + ' / ' + (prov.ref || '') + ' / ' + (prov.content_hash || '');
        p.style.whiteSpace = 'pre-wrap';
        p.style.overflowWrap = 'anywhere';
        detail.appendChild(p);
      }
    }

    const note = doc.createElement('p');
    note.textContent = 'Snapshot only; use Load to check for updates.';
    detail.appendChild(note);
    detail.scrollIntoView?.({ block: 'start' });
  }

  function validateEnvelope(data) {
    if (!data || typeof data !== 'object') return null;
    if (data.schema !== 'onoes-mind-handoff-catalog/v1') return null;
    if (data.source !== 'canonical_ledger') return null;
    if (!Array.isArray(data.records)) return null;
    if (typeof data.observedAt !== 'string' || data.observedAt.length === 0) return null;
    if (!Number.isFinite(Date.parse(data.observedAt))) return null;
    if (!('next_cursor' in data)) return null;
    return data;
  }

  function validateRawId(id) {
    return typeof id === 'string' && ID_RE.test(id);
  }

  async function doLoad(afterCursor) {
    if (!available || busy) return;
    if (rawCount >= MAX_ROWS && afterCursor !== null) return;
    busy = true;

    if (!afterCursor) clearState(true);

    const myEpoch = ++epoch;
    beginSnapshot?.(() => {
      if (myEpoch !== epoch || !available) return;
      clearState(true);
      setStatus('Library results cleared. Load shared handoffs to refresh the list.');
      syncControls();
    });
    busy = true;
    setStatus('Loading\u2026');
    syncControls();

    const limit = Math.min(PAGE_SIZE, MAX_ROWS - rawCount);
    const body = JSON.stringify({ limit, after: afterCursor || null });

    try {
      const data = await request('/api/mind/handoffs', { method: 'POST', body });
      if (myEpoch !== epoch || !available) return;

      const envelope = validateEnvelope(data);
      if (!envelope) {
        throw new Error('invalid envelope');
      }

      const records = envelope.records;
      const observedAt = envelope.observedAt;
      const nextCursor = envelope.next_cursor;

      if (records.length > limit) {
        throw new Error('records exceed requested limit');
      }

      if (records.length > 0) {
        if (nextCursor !== null && nextCursor !== records[records.length - 1].record_id) {
          throw new Error('next_cursor mismatch');
        }
      } else {
        if (nextCursor !== null) {
          throw new Error('next_cursor on empty page');
        }
      }

      let prevRawId = null;
      for (let i = 0; i < records.length; i++) {
        const raw = records[i];
        if (!raw || typeof raw !== 'object') {
          throw new Error('null or non-object raw record');
        }
        const rawId = raw.record_id;
        if (!validateRawId(rawId)) {
          throw new Error('invalid record_id');
        }
        if (/\s/.test(rawId)) {
          throw new Error('whitespace in record_id');
        }
        if (afterCursor && rawId <= afterCursor) {
          throw new Error('record_id not greater than after cursor');
        }
        if (prevRawId !== null && rawId <= prevRawId) {
          throw new Error('record_ids not strictly increasing');
        }
        if (rawIds.has(rawId)) {
          throw new Error('duplicate record_id');
        }
        prevRawId = rawId;
      }

      for (let i = 0; i < records.length; i++) {
        const raw = records[i];
        const rawId = raw.record_id;
        rawCount++;
        rawIds.add(rawId);

        const summary = handoffSummary(raw);
        if (summary === null) {
          malformedCount++;
          continue;
        }

        // Keep the source available for inspection. Only matched steps enter the
        // searchable snapshot, even when a mismatched record arrives first.
        summary.sourceMatched = matchesSource(summary);
        if (!summary.sourceMatched) summary.nextAction = null;
        summary.id = rawId;
        loadedSummaries.push(summary);
      }

      cursor = nextCursor;

      busy = false;
      if (myEpoch === epoch && available) syncControls();

      let statusText = 'Snapshot read: ' + observedAt + '. ' + loadedSummaries.length + ' loaded summar' + (loadedSummaries.length !== 1 ? 'ies' : 'y') + '.';
      if (malformedCount > 0) {
        statusText += ' ' + malformedCount + ' malformed record' + (malformedCount !== 1 ? 's' : '') + ' omitted.';
      }
      if (loadedSummaries.length === 0 && malformedCount === 0) {
        statusText = 'No shared handoffs found.';
      }
      if (rawCount >= MAX_ROWS) {
        statusText = '160 raw records loaded; limit reached.';
      }
      setStatus(statusText);
      renderList(searchInput.value);

    } catch (_e) {
      if (myEpoch !== epoch || !available) return;
      busy = false;
      if (myEpoch === epoch && available) syncControls();
      if (afterCursor) {
        setStatus('Earlier snapshot retained; more handoffs unavailable.');
      } else {
        clearState();
        setStatus('Handoff library unavailable. Try Load again when connected.');
      }
    }
  }

  loadBtn.addEventListener('click', () => doLoad(null));
  moreBtn.addEventListener('click', () => doLoad(cursor));

  searchInput.addEventListener('input', () => {
    replaceChildren(detail);
    detail.hidden = true;
    renderList(searchInput.value);
  });

  function setAvailable(val) {
    if (val) {
      // A routine controls refresh can repeat true during a read or after an empty result.
      if (!available) setStatus('Load handoffs to read a current snapshot.');
      available = true;
    } else {
      available = false;
      clearState();
      setStatus('Connect to browse shared handoffs.');
    }
    syncControls();
  }

  function clear() {
    available = false;
    clearState();
    setStatus('Connect to browse shared handoffs.');
    syncControls();
  }

  syncControls();

  return { setAvailable, clear };
}