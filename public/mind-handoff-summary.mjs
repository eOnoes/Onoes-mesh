/**
 * handoffSummary – display projection for Onoes handoff documents.
 * Pure function: no I/O, DOM, timers, network, or mutation of input.
 * @param {object} record – a canonical Mind catalog row
 * @returns {object|null} – whitelisted summary or null on any validation failure
 */
export function handoffSummary(record) {
  /* ---- 1. Record shape ---- */
  if (record === null || typeof record !== 'object' || Array.isArray(record)) {
    return null;
  }

  if (record.kind !== 'project_fact') return null;
  if (record.source_class !== 'agent_handoff') return null;

  if (typeof record.record_id !== 'string' || record.record_id.trim().length === 0 || record.record_id.length > 256) {
    return null;
  }

  if (typeof record.project_id !== 'string' || record.project_id.trim().length === 0 || record.project_id.length > 128) {
    return null;
  }

  if (typeof record.revision_id !== 'number' || !Number.isSafeInteger(record.revision_id) || record.revision_id <= 0) {
    return null;
  }

  /* ---- 2. Claim: string, UTF-8 1..32768 bytes, valid JSON object ---- */
  if (typeof record.claim !== 'string') return null;

  const claimBytes = new TextEncoder().encode(record.claim);
  if (claimBytes.length < 1 || claimBytes.length > 32768) return null;

  let doc;
  try {
    doc = JSON.parse(record.claim);
  } catch (_e) {
    return null;
  }

  if (doc === null || typeof doc !== 'object' || Array.isArray(doc)) return null;

  /* ---- 3. Document field validation ---- */
  if (doc.schema !== 'onoes-handoff/v1') return null;

  if (typeof doc.author !== 'string' || doc.author.trim().length === 0 || doc.author.length > 64) {
    return null;
  }

  if (typeof doc.handoff_id !== 'string' || doc.handoff_id.trim().length === 0 || doc.handoff_id.length > 256) {
    return null;
  }

  if (typeof doc.project_id !== 'string' || doc.project_id.trim().length === 0 || doc.project_id.length > 128) {
    return null;
  }

  if (doc.project_id !== record.project_id) return null;

  if (typeof doc.revision !== 'number' || !Number.isSafeInteger(doc.revision) || doc.revision <= 0) {
    return null;
  }

  if (typeof doc.next_action !== 'string' || doc.next_action.trim().length === 0 || doc.next_action.length > 4096) {
    return null;
  }

  /* ---- 4. Provenance ---- */
  if (!Array.isArray(record.provenance) || record.provenance.length > 100) {
    return null;
  }

  const provenance = [];
  for (let i = 0; i < record.provenance.length; i++) {
    const entry = record.provenance[i];
    if (entry === null || typeof entry !== 'object' || Array.isArray(entry)) {
      return null;
    }
    if (typeof entry.type !== 'string' || entry.type.length > 4096) return null;
    if (typeof entry.ref !== 'string' || entry.ref.length > 4096) return null;
    if (typeof entry.content_hash !== 'string' || entry.content_hash.length > 4096) return null;
    provenance.push({
      type: entry.type,
      ref: entry.ref,
      content_hash: entry.content_hash
    });
  }

  /* ---- 5. updatedAt ---- */
  let updatedAt = null;
  if (typeof doc.updated_at === 'string' && doc.updated_at.trim().length > 0 && doc.updated_at.length <= 100) {
    updatedAt = doc.updated_at;
  } else if (typeof doc.prepared_at === 'string' && doc.prepared_at.trim().length > 0 && doc.prepared_at.length <= 100) {
    updatedAt = doc.prepared_at;
  }

  /* ---- Return exactly 9 keys ---- */
  return {
    id: record.record_id,
    recordRevision: record.revision_id,
    handoffId: doc.handoff_id,
    projectId: doc.project_id,
    author: doc.author,
    documentRevision: doc.revision,
    nextAction: doc.next_action,
    updatedAt: updatedAt,
    provenance: provenance
  };
}
