/**
 * CCHI Claims Audit Portal — Frontend Logic
 * ==========================================
 * Handles: drag-drop upload, SSE progress stream,
 * live log, results table with filter+search, download.
 */

'use strict';

// ── STATE ───────────────────────────────────────────
const state = {
  jobId: null,
  files: { hospital: null, template: null },
  results: [],
  evtSource: null,
  filter: 'ALL',
};

// ── DOM REFS ─────────────────────────────────────────
const $ = id => document.getElementById(id);

const dropZones = {
  hospital: $('drop-hospital'),
  template: $('drop-template'),
};
const fileInputs = {
  hospital: $('file-hospital'),
  template: $('file-template'),
};
const selPanels = {
  hospital: $('sel-hospital'),
  template: $('sel-template'),
};
const fileNames = {
  hospital: $('fname-hospital'),
  template: $('fname-template'),
};

const btnStart    = $('btn-start');
const btnLoader   = $('btn-loader');
const btnDownload = $('btn-download');
const logBody     = $('log-body');
const resultsTbody = $('results-tbody');
const tableCount   = $('table-count');
const searchInput  = $('table-search');

// ── SECTIONS ─────────────────────────────────────────
const sections = {
  upload:  $('upload-section'),
  progress:$('progress-section'),
  results: $('results-section'),
};

// ── INIT ─────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  initDropZones();
  initFilters();
  btnStart.addEventListener('click', startAudit);
  $('btn-clear-log').addEventListener('click', () => { logBody.innerHTML = ''; });
  searchInput.addEventListener('input', renderTable);
});

// ── DRAG & DROP ──────────────────────────────────────
function initDropZones() {
  Object.entries(dropZones).forEach(([key, zone]) => {
    zone.addEventListener('click', () => fileInputs[key].click());

    zone.addEventListener('dragover', e => {
      e.preventDefault();
      zone.classList.add('drag-active');
    });
    zone.addEventListener('dragleave', () => zone.classList.remove('drag-active'));
    zone.addEventListener('drop', e => {
      e.preventDefault();
      zone.classList.remove('drag-active');
      const file = e.dataTransfer.files[0];
      if (file) setFile(key, file);
    });

    fileInputs[key].addEventListener('change', e => {
      if (e.target.files[0]) setFile(key, e.target.files[0]);
    });
  });

  // Clear buttons
  document.querySelectorAll('.file-clear').forEach(btn => {
    btn.addEventListener('click', e => {
      e.stopPropagation();
      clearFile(btn.dataset.target);
    });
  });
}

function setFile(key, file) {
  if (!file.name.match(/\.(xlsx|xls)$/i)) {
    showToast('يجب أن يكون الملف Excel (.xlsx أو .xls)', 'error');
    return;
  }
  state.files[key] = file;
  fileNames[key].textContent = file.name;
  selPanels[key].removeAttribute('hidden');
  dropZones[key].classList.add('has-file');
  dropZones[key].querySelector('.drop-icon').style.opacity = '0.4';
  updateStartBtn();
}

function clearFile(key) {
  state.files[key] = null;
  fileInputs[key].value = '';
  selPanels[key].setAttribute('hidden', true);
  dropZones[key].classList.remove('has-file');
  dropZones[key].querySelector('.drop-icon').style.opacity = '1';
  updateStartBtn();
}

function updateStartBtn() {
  btnStart.disabled = !(state.files.hospital && state.files.template);
}

// ── UPLOAD → START PIPELINE ───────────────────────────
async function startAudit() {
  btnStart.disabled = true;
  btnLoader.classList.remove('hidden');

  const formData = new FormData();
  formData.append('hospital_excel', state.files.hospital);
  formData.append('template_excel', state.files.template);

  try {
    const res = await fetch('/api/upload', { method: 'POST', body: formData });
    if (!res.ok) throw new Error(`Upload failed: ${res.status}`);
    const data = await res.json();
    state.jobId = data.job_id;

    $('job-id-label').textContent = `Job: ${state.jobId}`;
    sections.progress.classList.remove('hidden');
    sections.progress.scrollIntoView({ behavior: 'smooth', block: 'start' });

    startSSE(state.jobId);
  } catch (err) {
    showToast(`خطأ: ${err.message}`, 'error');
    btnStart.disabled = false;
  }
  btnLoader.classList.add('hidden');
}

// ── SSE STREAM ───────────────────────────────────────
function startSSE(jobId) {
  if (state.evtSource) state.evtSource.close();

  const es = new EventSource(`/api/status/${jobId}`);
  state.evtSource = es;

  es.onmessage = e => {
    let ev;
    try { ev = JSON.parse(e.data); } catch { return; }
    handleEvent(ev);
  };

  es.onerror = () => {
    appendLog({ type: 'warning', message: 'SSE connection dropped — checking results…', ts: now() });
    es.close();
  };
}

function handleEvent(ev) {
  if (ev.type === 'done' && ev.status === 'done') {
    state.evtSource?.close();
    fetchResults(state.jobId);
    return;
  }
  if (ev.type === 'done' && ev.status === 'error') {
    appendLog({ type: 'error', message: ev.error || 'Pipeline error', ts: now() });
    state.evtSource?.close();
    return;
  }

  appendLog(ev);

  // Update pipeline step UI
  if (ev.type === 'step_start' && ev.data?.step) stepActive(ev.data.step);
  if (ev.type === 'step_done'  && ev.data?.step) stepDone(ev.data.step);
}

// ── PIPELINE STEP UI ─────────────────────────────────
function stepActive(n) {
  const step = document.querySelector(`#pstep-${n}`);
  const icon = step?.querySelector('.pstep-icon');
  const stat = $(`pstep-status-${n}`);
  if (!step) return;
  step.classList.add('active');
  icon?.classList.replace('waiting', 'active');
  if (stat) stat.textContent = 'جارٍ…';
}

function stepDone(n) {
  const step = document.querySelector(`#pstep-${n}`);
  const icon = step?.querySelector('.pstep-icon');
  const stat = $(`pstep-status-${n}`);
  if (!step) return;
  step.classList.remove('active');
  step.classList.add('done');
  icon?.classList.replace('active', 'done');
  if (stat) stat.textContent = '✓ مكتمل';
}

// ── LOG ──────────────────────────────────────────────
function appendLog(ev) {
  const line = document.createElement('div');
  line.className = `log-line type-${ev.type || 'info'}`;
  line.innerHTML = `<span class="log-time">[${ev.ts || now()}]</span><span class="log-msg">${escHtml(ev.message || '')}</span>`;
  logBody.appendChild(line);
  logBody.scrollTop = logBody.scrollHeight;
}

// ── FETCH & RENDER RESULTS ───────────────────────────
async function fetchResults(jobId) {
  try {
    const res = await fetch(`/api/results/${jobId}`);
    if (!res.ok) throw new Error(`Results fetch failed: ${res.status}`);
    const data = await res.json();
    state.results = data.results || [];

    renderSummary();
    renderTable();
    sections.results.classList.remove('hidden');
    sections.results.scrollIntoView({ behavior: 'smooth', block: 'start' });
    btnDownload.classList.remove('hidden');
    btnDownload.onclick = () => window.location.href = `/api/download/${jobId}`;
    $('server-status').textContent = '✅ اكتملت المراجعة';
  } catch (err) {
    appendLog({ type: 'error', message: `Failed loading results: ${err.message}`, ts: now() });
  }
}

function renderSummary() {
  const total    = state.results.length;
  const approved = state.results.filter(r => r.final_decision === 'APPROVED').length;
  const rejected = state.results.filter(r => r.final_decision === 'REJECTED').length;
  const pending  = state.results.filter(r => r.final_decision === 'PENDING').length;

  $('summary-row').innerHTML = `
    <div class="summary-card total">
      <div class="s-value">${total}</div>
      <div class="s-label">إجمالي المطالبات<br>Total Claims</div>
    </div>
    <div class="summary-card approved">
      <div class="s-value">${approved}</div>
      <div class="s-label">موافق عليها<br>Approved</div>
    </div>
    <div class="summary-card rejected">
      <div class="s-value">${rejected}</div>
      <div class="s-label">مرفوضة<br>Rejected</div>
    </div>
    <div class="summary-card pending">
      <div class="s-value">${pending}</div>
      <div class="s-label">معلقة<br>Pending</div>
    </div>
  `;
}

function renderTable() {
  const query  = (searchInput.value || '').toLowerCase();
  const filter = state.filter;

  const filtered = state.results.filter(r => {
    const matchFilter = filter === 'ALL' || r.final_decision === filter ||
      (filter === 'ADJUSTED' && r.doa_adjusted);
    const matchSearch = !query ||
      String(r.claim_id || '').toLowerCase().includes(query) ||
      String(r.provider_name || '').toLowerCase().includes(query) ||
      String(r.patient_iqama || '').toLowerCase().includes(query) ||
      String(r.rejection_code || '').toLowerCase().includes(query);
    return matchFilter && matchSearch;
  });

  resultsTbody.innerHTML = filtered.map((r, i) => {
    const decisionBadge = decisionHtml(r.final_decision);
    const visaHtml      = visaIndicator(r.visa_valid, r.visa_status);
    const rejCode       = r.rejection_code && r.rejection_code !== '—'
      ? `<span class="rej-code">${escHtml(r.rejection_code)}</span>`
      : '<span style="color:var(--text-muted)">—</span>';

    // DOA adjusted badge
    const doaOriginal = escHtml(r.doa_original || r.doa || '—');
    const doaAdjusted = r.doa_adjusted
      ? `<span class="badge" style="background:rgba(245,158,11,0.15);color:#f59e0b;border:1px solid rgba(245,158,11,0.3)" title="${escHtml(r.doa_note || '')}">${escHtml(r.doa || '')} ⚠</span>`
      : `<span class="mono">${escHtml(r.doa || '—')}</span>`;

    // DOD flag
    const dodCell = r.dod_flag
      ? `<span class="badge" style="background:rgba(139,92,246,0.15);color:#a78bfa;border:1px solid rgba(139,92,246,0.3)" title="${escHtml(r.dod_note || '')}">${escHtml(r.dod || '')} ⚠</span>`
      : `<span class="mono">${escHtml(r.dod || '—')}</span>`;

    return `
      <tr>
        <td class="mono">${i + 1}</td>
        <td class="mono">${escHtml(r.claim_id || '')}</td>
        <td style="max-width:130px;overflow:hidden;text-overflow:ellipsis">${escHtml(r.provider_name || '')}</td>
        <td class="mono">${doaOriginal}</td>
        <td>${doaAdjusted}</td>
        <td>${dodCell}</td>
        <td>${nphiesStatus(r.nphies_status)}</td>
        <td class="mono">${escHtml(r.nphies_approval || '—')}</td>
        <td class="mono">${escHtml(r.visa_start || '—')}</td>
        <td class="mono">${escHtml(r.visa_expiry || '—')}</td>
        <td>${visaHtml}</td>
        <td>${decisionBadge}</td>
        <td>${rejCode}</td>
      </tr>
    `;
  }).join('');

  tableCount.textContent = `عرض ${filtered.length} من أصل ${state.results.length} مطالبة`;
}

function decisionHtml(decision) {
  const map = {
    APPROVED: ['badge-approved', 'موافق'],
    REJECTED: ['badge-rejected', 'مرفوض'],
    PENDING:  ['badge-pending',  'معلق'],
  };
  const [cls, label] = map[decision] || ['badge-unknown', decision || '—'];
  return `<span class="badge ${cls}">${label}</span>`;
}

function visaIndicator(valid, status) {
  const cls = valid === true ? 'valid' : valid === false ? 'invalid' : 'unknown';
  const label = status || (valid ? 'صالح' : 'غير صالح');
  return `<span class="visa-dot ${cls}">${escHtml(label)}</span>`;
}

function nphiesStatus(status) {
  const icons = {
    FOUND:              '🟢',
    NOT_FOUND:          '🔴',
    PORTAL_UNAVAILABLE: '🟡',
    ERROR:              '🔴',
    UNKNOWN:            '⚪',
  };
  return `${icons[status] || '⚪'} <span style="font-size:0.78rem;font-family:var(--font-mono)">${escHtml(status || 'UNKNOWN')}</span>`;
}

// ── FILTERS ──────────────────────────────────────────
function initFilters() {
  // Dynamically add 'DOA Adjusted' filter button
  const fg = document.getElementById('filter-group');
  if (fg && !fg.querySelector('[data-filter="ADJUSTED"]')) {
    const btn = document.createElement('button');
    btn.className = 'filter-btn';
    btn.dataset.filter = 'ADJUSTED';
    btn.textContent = 'تعديل DOA';
    btn.style.color = '#f59e0b';
    fg.appendChild(btn);
  }
  document.querySelectorAll('.filter-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      state.filter = btn.dataset.filter;
      renderTable();
    });
  });
}

// ── TOAST ─────────────────────────────────────────────
function showToast(msg, type = 'info') {
  const el = document.createElement('div');
  const colors = { info: '#3b82f6', error: '#ef4444', success: '#22c55e' };
  Object.assign(el.style, {
    position: 'fixed', bottom: '24px', left: '50%', transform: 'translateX(-50%)',
    background: colors[type] || colors.info, color: '#fff',
    padding: '10px 22px', borderRadius: '8px',
    fontFamily: 'var(--font-main)', fontSize: '0.88rem',
    boxShadow: '0 4px 16px rgba(0,0,0,0.3)', zIndex: 9999,
    opacity: 0, transition: 'opacity 0.3s',
  });
  el.textContent = msg;
  document.body.appendChild(el);
  requestAnimationFrame(() => { el.style.opacity = 1; });
  setTimeout(() => {
    el.style.opacity = 0;
    setTimeout(() => el.remove(), 400);
  }, 3500);
}

// ── HELPERS ──────────────────────────────────────────
function escHtml(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function now() {
  return new Date().toLocaleTimeString('en-GB', { hour12: false });
}
