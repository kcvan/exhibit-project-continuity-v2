// Morning-After Recovery Viewer Controller
// Strictly pull-only SSE + Web Crypto SHA-256 snapshot verification + zero tab-to-tab experiential bleed
// + single host ARIA live region (#host-live-region). Pure DOM node creation, zero inline styles.

const $ = (id) => document.getElementById(id);

const viewerState = {
  data: null, // { snapshot, snapshot_sha256 }
  selectedAttemptId: 'attempt-wick-b',
  localTheme: 'dark', // 'dark' | 'linen' (tab-local!)
  inkOnly: false,
  contrastBoost: false,
  liveSync: true,
  appliedStateSeq: 0,
  latestNotice: null,
  isBehindServer: false,
  sseNoticesReceived: 0,
  ssePullsCompleted: 0,
  lastLocalStaleReceipt: null,
  busy: false,
  eventSource: null,
};

function canonicalJsonString(value) {
  if (value === null || typeof value !== 'object') {
    return JSON.stringify(value);
  }
  if (Array.isArray(value)) {
    return `[${value.map((item) => canonicalJsonString(item)).join(',')}]`;
  }
  const keys = Object.keys(value).sort();
  return `{${keys.map((k) => `${JSON.stringify(k)}:${canonicalJsonString(value[k])}`).join(',')}}`;
}

async function computeCanonicalSha256(obj) {
  const bytes = new TextEncoder().encode(canonicalJsonString(obj));
  const digest = await crypto.subtle.digest('SHA-256', bytes);
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('');
}

async function verifyPulledState(statePkg, expectedSha = null) {
  if (!statePkg || !statePkg.snapshot || typeof statePkg.snapshot_sha256 !== 'string') {
    return { ok: false, code: 'REFUSE_PULLED_DIGEST_MISMATCH' };
  }
  const computed = await computeCanonicalSha256(statePkg.snapshot);
  if (computed !== statePkg.snapshot_sha256) {
    return { ok: false, code: 'REFUSE_PULLED_DIGEST_MISMATCH', computed, reported: statePkg.snapshot_sha256 };
  }
  if (expectedSha && computed !== expectedSha) {
    return { ok: false, code: 'REFUSE_PULLED_DIGEST_MISMATCH', computed, expectedSha };
  }
  return { ok: true, code: 'VERIFIED', computed };
}

function hostAnnounce(text) {
  const region = $('host-live-region');
  if (!region) return;
  const clean = String(text || '').replace(/[\r\n\t]+/g, ' ').trim().slice(0, 180);
  region.textContent = '';
  requestAnimationFrame(() => {
    region.textContent = clean;
  });
}

function renderCarrier(hostId, posture, qualifier) {
  const host = $(hostId);
  if (!host) return;
  const Kit = globalThis.FBKit;
  if (Kit && typeof Kit.createCarrier === 'function') {
    host.replaceChildren(Kit.createCarrier(posture, qualifier || ''));
    return;
  }
  const span = document.createElement('span');
  span.className = 'fb-carrier';
  span.dataset.posture = posture || 'projection';
  span.textContent = `${posture}: ${qualifier || ''}`;
  host.replaceChildren(span);
}

async function api(action, payload = {}) {
  const res = await fetch('/api', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action, payload }),
  });
  const data = await res.json();
  if (!data.ok) {
    throw new Error(data.reason || data.code || 'Request refused');
  }
  return data;
}

function renderAttemptList(snap) {
  const list = $('attempt-selector-list');
  if (!list) return;
  const frag = document.createDocumentFragment();
  for (const aid of snap.attempt_order) {
    const view = snap.views[aid];
    if (!view) continue;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.id = `select-${aid}`;
    btn.className = 'fb-btn cont-attempt-btn';
    btn.dataset.variant = 'quiet';
    btn.setAttribute('aria-pressed', String(viewerState.selectedAttemptId === aid));

    const title = document.createElement('span');
    title.className = 'cont-attempt-btn-title';
    title.textContent = aid === 'attempt-wick-b' ? "Wick's alternative — retained" : view.title;

    const sub = document.createElement('span');
    sub.className = 'cont-attempt-btn-sub';
    sub.textContent = `${view.attribution.principal_id} · ${view.standing_dimensions.current_publication.state}`;

    btn.append(title, sub);
    btn.addEventListener('click', () => {
      viewerState.selectedAttemptId = aid;
      renderAll();
      hostAnnounce(`Viewing ${title.textContent}.`);
    });
    frag.append(btn);
  }
  list.replaceChildren(frag);
}

function renderClaimPopulations(snap) {
  const box = $('claim-populations-list');
  if (!box) return;
  const frag = document.createDocumentFragment();
  for (const [cid, row] of Object.entries(snap.claim_populations)) {
    const item = document.createElement('div');
    item.className = 'cont-kv-item';
    const left = document.createElement('span');
    left.textContent = cid;
    const right = document.createElement('span');
    right.className = 'cont-kv-mono';
    right.textContent = `${row.verdict} (${row.achieved_cold_grade}/${row.minimum_cold_grade})`;
    item.append(left, right);
    frag.append(item);
  }
  box.replaceChildren(frag);
}

function renderResidentMonitor(snap, sha) {
  const ctrl = snap.current_control;
  renderCarrier('res-control-carrier', 'admitted', `${ctrl.label} · ${ctrl.policy_revision}`);
  $('res-control-meta').textContent = `oid=${ctrl.control_oid.slice(0, 16)} · accepted=${ctrl.accepted_attempt_id || 'base'}`;

  const lastAct = viewerState.lastLocalStaleReceipt || snap.last_action_receipt;
  if (lastAct) {
    const posture = lastAct.verdict === 'ADMIT' ? 'admitted' : (lastAct.verdict === 'REFUSE' ? 'refused' : 'held');
    const qual = lastAct.reason_code || `${lastAct.kind} · ${lastAct.verdict}`;
    renderCarrier('res-action-carrier', posture, qual);
    $('res-action-meta').textContent = lastAct.detail || '';
  } else {
    renderCarrier('res-action-carrier', 'admitted', `Cold grade ${snap.achieved_cold_grade}`);
    $('res-action-meta').textContent = 'Recovered from self-contained Git bundles; 0 worktrees.';
  }

  const syncBtn = $('btn-toggle-sync');
  if (syncBtn) {
    syncBtn.setAttribute('aria-pressed', String(viewerState.liveSync));
    syncBtn.textContent = viewerState.liveSync ? 'Sync: On' : 'Sync: Paused';
  }
  if (!viewerState.liveSync && viewerState.isBehindServer && viewerState.latestNotice) {
    renderCarrier(
      'res-sync-carrier',
      'held',
      `Paused seq ${viewerState.appliedStateSeq} (server seq ${viewerState.latestNotice.state_seq})`
    );
  } else if (!viewerState.liveSync) {
    renderCarrier('res-sync-carrier', 'held', `Paused · seq ${viewerState.appliedStateSeq}`);
  } else {
    renderCarrier('res-sync-carrier', 'admitted', `Live pull · seq ${viewerState.appliedStateSeq}`);
  }
  $('res-digest-meta').textContent = `sha256=${sha.slice(0, 20)} · grade=${snap.achieved_cold_grade}`;
}

function renderHeroAndQuestions(snap) {
  const aid = viewerState.selectedAttemptId;
  const view = snap.views[aid] || snap.views[snap.attempt_order[0]];
  if (!view) return;
  const dims = view.standing_dimensions;
  const q = view.five_questions;

  $('hero-title').textContent = aid === 'attempt-wick-b'
    ? "Wick's alternative — retained"
    : view.title;
  $('hero-synthetic-tag').textContent = 'Synthetic fixture · Recovered task';
  $('hero-attribution-tag').textContent = `${view.attribution.display_name} (${view.attribution.principal_id})`;
  $('hero-assessment-basis').textContent = `Assessment basis: ${view.assessment_basis}`;

  // Stale PASS badge NEVER enables Publish Unchanged (C17 ProjectionStandingCourt!)
  const pubBtn = $('btn-publish-unchanged');
  const canPub = Boolean(dims.current_publication.can_publish_unchanged);
  pubBtn.disabled = !canPub;
  pubBtn.setAttribute('aria-disabled', String(!canPub));

  // 5 separate standing dimensions (crisp single-line GPDS carrier pills + full explanatory line below)
  renderCarrier('dim-retention-carrier', dims.retention.posture, dims.retention.posture === 'admitted' ? '3 repos' : 'Missing');
  $('dim-retention-text').textContent = dims.retention.state;

  const histContractsBrief = q.q3_historical_composition_and_obligations.historical_contracts;
  const histRangeQual = `${histContractsBrief.consumer.required_min}-${histContractsBrief.consumer.required_max}`;
  renderCarrier('dim-historical-carrier', dims.historical_evidence.posture, histRangeQual);
  $('dim-historical-text').textContent = dims.historical_evidence.state;

  const replayQual = dims.new_replay.posture === 'admitted' ? snap.achieved_cold_grade : (dims.new_replay.posture === 'refused' ? 'Failed' : 'Pending');
  renderCarrier('dim-replay-carrier', dims.new_replay.posture, replayQual);
  $('dim-replay-text').textContent = dims.new_replay.state;

  const pubQual = dims.current_publication.posture === 'admitted'
    ? snap.current_control.label
    : (dims.current_publication.posture === 'refused' ? 'Stale' : 'Ready');
  renderCarrier('dim-publication-carrier', dims.current_publication.posture, pubQual);
  $('dim-publication-text').textContent = dims.current_publication.state;

  const lineageQual = dims.lineage.successors.length > 0
    ? `+${dims.lineage.successors.length} succ`
    : (dims.lineage.predecessor_attempt_ids.length > 0 ? 'Derived' : 'Origin');
  renderCarrier('dim-lineage-carrier', dims.lineage.posture, lineageQual);
  $('dim-lineage-text').textContent = dims.lineage.state;

  // 5 questions
  $('q1-intent').textContent = q.q1_intent_and_behavior.intent;
  $('q1-preserve').textContent = `Behavior to preserve: ${q.q1_intent_and_behavior.behavior_to_preserve}`;

  const histContracts = q.q3_historical_composition_and_obligations.historical_contracts;
  $('q3-summary').textContent =
    `Base ${q.q3_historical_composition_and_obligations.base_control_label} (${q.q3_historical_composition_and_obligations.base_control_oid.slice(0, 12)}) · ` +
    `Carrier ${histContracts.carrier.width_bits}-bit (${histContracts.carrier.encoding}) · ` +
    `Consumer required ${histContracts.consumer.required_min}..=${histContracts.consumer.required_max}.`;
  $('q3-obligations').textContent = `Obligations: ${q.q3_historical_composition_and_obligations.obligation_population_id}`;

  $('q4-stale').textContent = dims.current_publication.reason;
  const join = q.q4_why_unchanged_publication_blocked.current_combination_range_court;
  $('q4-join').textContent = `Current combination (DeclaredRangeCourt): ${join.verdict} (${join.reason_code}) — ${join.detail}`;

  const oqs = q.q5_open_questions_and_successors.open_questions;
  $('q5-open-question').textContent = oqs.length > 0 ? oqs.join(' ') : 'No open questions recorded on this attempt.';
  const succs = q.q5_open_questions_and_successors.successors;
  $('q5-successor').textContent = succs.length > 0
    ? `Successor(s): ${succs.map((s) => `${s.attempt_id} by ${s.attribution.display_name} (${s.relationship})`).join('; ')}`
    : (dims.lineage.predecessor_attempt_ids.length > 0
      ? `Derived from predecessor(s): ${dims.lineage.predecessor_attempt_ids.join(', ')}`
      : 'No successor linked yet.');

  $('q2-desc').textContent = q.q2_exact_edits.change_description;
  const diffEntries = Object.entries(q.q2_exact_edits.unified_diffs);
  $('q2-diff').textContent = diffEntries.length > 0
    ? diffEntries.map(([rid, d]) => `=== ${rid} ===\n${d}`).join('\n')
    : 'No source diff against base control.';

  // Proof drawer
  const oidBox = $('proof-oids-list');
  const oidFrag = document.createDocumentFragment();
  const oidRows = [
    ['Attempt OID (sha256)', view.attempt_oid],
    ['WorldManifest SHA-256', q.q2_exact_edits.world_manifest ? (snap.views[aid].five_questions.q2_exact_edits.world_manifest.repositories.map((r) => `${r.repo_id}@${r.commit_oid.slice(0, 12)}`).join(' · ')) : ''],
    ['Handoff Archive SHA-256', snap.handoff_archive_sha256],
    ['Pinned Toolchain', snap.toolchain_inventory.toolchain_id],
  ];
  for (const [k, v] of oidRows) {
    const row = document.createElement('div');
    row.className = 'cont-kv-item';
    const l = document.createElement('span');
    l.textContent = k;
    const r = document.createElement('span');
    r.className = 'cont-kv-mono';
    r.textContent = v;
    row.append(l, r);
    oidFrag.append(row);
  }
  oidBox.replaceChildren(oidFrag);

  const courtBox = $('proof-courts-list');
  const cFrag = document.createDocumentFragment();
  for (const cid of Object.keys(snap.courts).sort()) {
    const c = snap.courts[cid];
    const row = document.createElement('div');
    row.className = 'cont-kv-item';
    const l = document.createElement('span');
    l.textContent = `${c.court_id} · ${c.name}`;
    const r = document.createElement('span');
    r.className = 'cont-kv-mono';
    r.textContent = `${c.verdict} (${c.reason_code})`;
    row.append(l, r);
    cFrag.append(row);
  }
  courtBox.replaceChildren(cFrag);

  const unresBox = $('proof-unresolved-list');
  const uFrag = document.createDocumentFragment();
  for (const line of snap.unresolved_boundaries) {
    const row = document.createElement('div');
    row.className = 'cont-kv-item';
    row.textContent = line;
    uFrag.append(row);
  }
  unresBox.replaceChildren(uFrag);
}

function applyLocalTheme() {
  document.documentElement.dataset.theme = viewerState.localTheme;
  const btn = $('btn-local-theme');
  if (btn) {
    btn.textContent = viewerState.localTheme === 'dark' ? 'Theme: Dark' : 'Theme: Linen';
    btn.dataset.themeMode = viewerState.localTheme;
  }
}

function renderAll() {
  if (!viewerState.data) return;
  const snap = viewerState.data.snapshot;
  const sha = viewerState.data.snapshot_sha256;
  $('cold-grade-badge').textContent = `Grade ${snap.achieved_cold_grade}`;
  $('courts-summary-tag').textContent = `${Object.keys(snap.courts).length} Courts`;
  applyLocalTheme();
  renderAttemptList(snap);
  renderClaimPopulations(snap);
  renderResidentMonitor(snap, sha);
  renderHeroAndQuestions(snap);
}

async function applyVerifiedState(statePkg, expectedSha = null) {
  const verdict = await verifyPulledState(statePkg, expectedSha);
  if (!verdict.ok) {
    hostAnnounce('Pulled viewer snapshot refused: REFUSE_PULLED_DIGEST_MISMATCH.');
    return false;
  }
  viewerState.data = statePkg;
  viewerState.appliedStateSeq = Number(statePkg.snapshot.state_seq || 0);
  if (!viewerState.latestNotice || viewerState.appliedStateSeq >= Number(viewerState.latestNotice.state_seq || 0)) {
    viewerState.isBehindServer = false;
  }
  renderAll();
  return true;
}

async function pullFromNotice(notice) {
  if (!viewerState.liveSync || viewerState.busy) return;
  if (notice && Number(notice.state_seq || 0) <= viewerState.appliedStateSeq) return;
  viewerState.busy = true;
  try {
    const res = await api('state.get');
    const ok = await applyVerifiedState(res.state, notice?.snapshot_sha256 || null);
    if (ok) {
      viewerState.ssePullsCompleted += 1;
    }
  } finally {
    viewerState.busy = false;
  }
}

function connectPullOnlySse() {
  if (typeof EventSource === 'undefined') return;
  const es = new EventSource('/events');
  es.addEventListener('control_available', (ev) => {
    try {
      const notice = JSON.parse(ev.data);
      viewerState.sseNoticesReceived += 1;
      viewerState.latestNotice = notice;
      if (Number(notice.state_seq || 0) <= viewerState.appliedStateSeq) return;
      if (viewerState.liveSync) {
        void pullFromNotice(notice);
      } else {
        viewerState.isBehindServer = true;
        renderAll();
        hostAnnounce(`Sync paused on seq ${viewerState.appliedStateSeq}; server is at seq ${notice.state_seq}.`);
      }
    } catch {
      // ignore malformed SSE frame
    }
  });
  viewerState.eventSource = es;
  window.addEventListener('pagehide', () => es.close());
}

function wireControls() {
  $('btn-local-theme').addEventListener('click', () => {
    viewerState.localTheme = viewerState.localTheme === 'dark' ? 'linen' : 'dark';
    applyLocalTheme();
  });

  $('btn-toggle-sync').addEventListener('click', async () => {
    viewerState.liveSync = !viewerState.liveSync;
    if (!viewerState.liveSync) {
      renderAll();
      hostAnnounce('Live pull-only sync paused; local view remains frozen.');
      return;
    }
    const res = await api('state.get');
    await applyVerifiedState(res.state);
    viewerState.ssePullsCompleted += 1;
    hostAnnounce('Live pull-only sync resumed and verified.');
  });

  $('toggle-contrast-boost').addEventListener('click', () => {
    viewerState.contrastBoost = !viewerState.contrastBoost;
    document.documentElement.dataset.contrastBoost = viewerState.contrastBoost ? 'true' : 'false';
    $('toggle-contrast-boost').setAttribute('aria-pressed', String(viewerState.contrastBoost));
  });

  $('toggle-ink-only').addEventListener('click', () => {
    viewerState.inkOnly = !viewerState.inkOnly;
    document.documentElement.dataset.inkOnly = viewerState.inkOnly ? 'true' : 'false';
    $('toggle-ink-only').setAttribute('aria-pressed', String(viewerState.inkOnly));
  });

  $('btn-replay-attempt').addEventListener('click', async () => {
    if (viewerState.busy) return;
    viewerState.busy = true;
    try {
      const aid = viewerState.selectedAttemptId;
      const res = await api('execution.replay', { attempt_id: aid });
      viewerState.lastLocalStaleReceipt = null;
      await applyVerifiedState(res.state);
      hostAnnounce(`Replayed ${aid}: ${res.receipt.semantic_result}.`);
    } finally {
      viewerState.busy = false;
    }
  });

  $('btn-test-stale-refusal').addEventListener('click', async () => {
    if (viewerState.busy || !viewerState.data) return;
    viewerState.busy = true;
    try {
      const aid = viewerState.selectedAttemptId;
      const view = viewerState.data.snapshot.views[aid];
      const baseOid = view.five_questions.q3_historical_composition_and_obligations.base_control_oid;
      const res = await api('publication.test_stale', {
        attempt_id: aid,
        expected_control_oid: baseOid,
      });
      viewerState.lastLocalStaleReceipt = {
        kind: 'publication.test_stale',
        attempt_id: aid,
        verdict: res.receipt.verdict,
        reason_code: res.receipt.reason_code,
        detail: res.receipt.detail,
      };
      renderAll();
      hostAnnounce(`Stale publication test: ${res.receipt.verdict} (${res.receipt.reason_code}).`);
    } finally {
      viewerState.busy = false;
    }
  });
}

window.__continuityViewer = {
  getState: () => ({
    selectedAttemptId: viewerState.selectedAttemptId,
    localTheme: viewerState.localTheme,
    effectiveTheme: document.documentElement.dataset.theme,
    inkOnly: viewerState.inkOnly,
    contrastBoost: viewerState.contrastBoost,
    liveSync: viewerState.liveSync,
    appliedStateSeq: viewerState.appliedStateSeq,
    isBehindServer: viewerState.isBehindServer,
    ssePullsCompleted: viewerState.ssePullsCompleted,
    snapshotSha256: viewerState.data?.snapshot_sha256 || null,
    lastLocalStaleReceipt: viewerState.lastLocalStaleReceipt,
  }),
  verifyPulledState,
};

async function init() {
  wireControls();
  const res = await api('state.get');
  const ok = await applyVerifiedState(res.state);
  if (!ok) {
    throw new Error('REFUSE_PULLED_DIGEST_MISMATCH');
  }
  connectPullOnlySse();
  hostAnnounce("Morning-After Viewer ready. Showing Wick's retained alternative.");
  document.body.dataset.ready = 'true';
}

init().catch((err) => {
  console.error('Morning-After Viewer init failed:', err);
  document.body.dataset.ready = 'error';
});
