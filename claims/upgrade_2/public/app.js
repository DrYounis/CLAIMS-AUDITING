// ── State ──
let guids = [];
let auditedGuids = new Set();
let selectedGuid = null;
let selectedData = null;

// ── DOM refs ──
const $statusDot = document.getElementById("status-dot");
const $statusText = document.getElementById("status-text");
const $dropZone = document.getElementById("drop-zone");
const $excelInput = document.getElementById("excel-input");
const $excelInfo = document.getElementById("excel-info");
const $excelName = document.getElementById("excel-name");
const $excelStats = document.getElementById("excel-stats");
const $guidList = document.getElementById("guid-list");
const $emptyState = document.getElementById("empty-state");
const $detailView = document.getElementById("detail-view");
const $detailGuid = document.getElementById("detail-guid");
const $detailItems = document.getElementById("detail-items");
const $pdfStatus = document.getElementById("pdf-status");
const $auditBtn = document.getElementById("audit-btn");
const $auditResult = document.getElementById("audit-result");
const $runInfo = document.getElementById("run-info");
const $downloadBtn = document.getElementById("download-btn");

// ── Init ──
fetchStatus();
// Poll status every 30s
setInterval(fetchStatus, 30000);

// ── Drag & Drop ──
$dropZone.addEventListener("click", () => $excelInput.click());
$dropZone.addEventListener("dragover", (e) => { e.preventDefault(); $dropZone.classList.add("drag-over"); });
$dropZone.addEventListener("dragleave", () => $dropZone.classList.remove("drag-over"));
$dropZone.addEventListener("drop", (e) => {
  e.preventDefault();
  $dropZone.classList.remove("drag-over");
  const file = e.dataTransfer.files[0];
  if (file) uploadExcel(file);
});
$excelInput.addEventListener("change", () => {
  const file = $excelInput.files[0];
  if (file) uploadExcel(file);
});

// ── Fetch status (audited GUIDs) ──
async function fetchStatus() {
  try {
    const res = await fetch("/api/status");
    const data = await res.json();
    if (data.auditedGuids) {
      auditedGuids = new Set(data.auditedGuids);
    }
    if (data.total > 0) {
      $runInfo.textContent = `${data.total} claims audited`;
    }
    // Re-render GUID list to update badges
    renderGuidList();
  } catch {}
}

// ── Upload Excel ──
async function uploadExcel(file) {
  $statusDot.className = "dot busy";
  $statusText.textContent = "Parsing Excel...";
  $auditBtn.disabled = true;

  const form = new FormData();
  form.append("excel", file);

  try {
    const res = await fetch("/api/excel", { method: "POST", body: form });
    const data = await res.json();

    if (data.error) {
      alert("Error: " + data.error);
      return;
    }

    guids = data.guids;
    $excelName.textContent = `📊 ${data.fileName}`;
    $excelStats.textContent = `${guids.length} GUIDs`;
    $excelInfo.classList.remove("hidden");

    renderGuidList();
    $statusDot.className = "dot ok";
    $statusText.textContent = `Loaded ${guids.length} claims`;
    $downloadBtn.disabled = false;
  } catch (e) {
    $statusDot.className = "dot err";
    $statusText.textContent = "Upload failed";
  }
}

// ── Render GUID list ──
function renderGuidList() {
  $guidList.innerHTML = guids.map(g => {
    const isAudited = auditedGuids.has(g.guid);
    const isSelected = selectedGuid === g.guid;
    return `
      <div class="guid-row ${isSelected ? 'selected' : ''}" onclick="selectGuid('${g.guid}')">
        <div>
          <div class="guid-short">${g.guid.slice(-16)}</div>
          <div class="icd10">ICD-10: ${g.icd10} | ${g.items.length} items</div>
        </div>
        <span class="badge ${isAudited ? 'badge-audited' : 'badge-pending'}">${isAudited ? '✅' : '⏳'}</span>
      </div>
    `;
  }).join("");
}

// ── Select GUID ──
function selectGuid(guid) {
  selectedGuid = guid;
  selectedData = guids.find(g => g.guid === guid);

  if (!selectedData) return;

  renderGuidList();
  $emptyState.classList.add("hidden");
  $detailView.classList.remove("hidden");
  $auditResult.innerHTML = "";

  $detailGuid.textContent = `Claim: ${guid}`;

  // Render items table
  $detailItems.innerHTML = `
    <table>
      <thead><tr><th>#</th><th>Item Code</th><th>Description</th><th>Qty</th></tr></thead>
      <tbody>
        ${selectedData.items.map((item, i) => `
          <tr>
            <td>${i + 1}</td>
            <td><code>${item.itemCode}</code></td>
            <td>${item.itemDescription}</td>
            <td>${item.qtyApproved}</td>
          </tr>
        `).join("")}
      </tbody>
    </table>
  `;

  // PDF step - show as placeholder
  $pdfStatus.className = "step-badge pending";
  $pdfStatus.textContent = "⚠️ PDF not yet downloaded from NPHIES portal";

  // Enable audit button
  $auditBtn.disabled = false;
}

// ── Run AI Audit ──
async function runAudit() {
  if (!selectedData) return;

  $auditBtn.disabled = true;
  $auditBtn.textContent = "⏳ Auditing...";
  $statusDot.className = "dot busy";
  $statusText.textContent = "AI reviewing claim...";

  try {
    const res = await fetch("/api/audit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        guid: selectedData.guid,
        icd10: selectedData.icd10,
        items: selectedData.items,
        admissionDate: selectedData.admissionDate,
        dischargeDate: selectedData.dischargeDate,
      }),
    });

    const data = await res.json();

    if (data.error) {
      if (data.needsPdf) {
        $pdfStatus.className = "step-badge pending";
        $pdfStatus.textContent = "⚠️ " + data.error;
      } else {
        alert("Audit error: " + data.error);
      }
      $auditBtn.textContent = "🔍 Retry Audit";
      $auditBtn.disabled = false;
      $statusDot.className = "dot err";
      $statusText.textContent = "Audit failed";
      return;
    }

    const result = data.result;

    // Mark as audited
    auditedGuids.add(selectedData.guid);
    renderGuidList();

    // Show result card
    $auditResult.innerHTML = `
      <div class="audit-card">
        <div class="ruling ${result.justification}">${getRulingEmoji(result.justification)} ${result.justification}</div>
        <div class="meta">Run: ${data.runId} | ${new Date().toLocaleTimeString()}</div>

        <div>
          <span class="field"><strong>File #:</strong> ${result.fileNumber || "—"}</span>
          <span class="field"><strong>Admit:</strong> ${result.admissionDate || "—"}</span>
          <span class="field"><strong>Discharge:</strong> ${result.dischargeDate || "—"}</span>
          <span class="field"><strong>Visa:</strong> ${result.visaNumber || "—"}</span>
        </div>
        <div style="margin-top:4px">
          <span class="field"><strong>LOS:</strong> ${result.losCategory} (${result.losDays}d) — ${result.losJustified ? "✅ justified" : "⚠️"}</span>
        </div>

        <div style="margin-top:12px">
          <strong>Items:</strong> ${result.items.filter(i => i.justified).length}/${result.items.length} justified
        </div>
        <table style="margin-top:6px">
          <thead><tr><th>Code</th><th>Justified</th><th>Reason</th></tr></thead>
          <tbody>
            ${result.items.map(item => `
              <tr>
                <td><code>${item.itemCode}</code></td>
                <td>${item.justified ? "✅" : "❌"}</td>
                <td style="font-size:11px">${item.reason}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>

        ${result.discrepancies.length > 0 ? `
          <div style="margin-top:8px;color:#e65100;font-size:12px">
            ⚠️ ${result.discrepancies.length} discrepancies: ${result.discrepancies.join("; ")}
          </div>
        ` : ""}

        ${result.notes ? `
          <div style="margin-top:8px;font-size:12px;color:#555">
            <strong>Notes:</strong> ${result.notes}
          </div>
        ` : ""}
      </div>
    `;

    $pdfStatus.className = "step-badge ok";
    $pdfStatus.textContent = "✅ PDF processed via MD: " + (data.mdPath || "unknown");

    $auditBtn.textContent = "🔍 Re-run Audit";
    $auditBtn.disabled = false;
    $statusDot.className = "dot ok";
    $statusText.textContent = `Audit complete: ${result.justification}`;

    // Refresh status
    fetchStatus();
  } catch (e) {
    $auditBtn.textContent = "🔍 Retry Audit";
    $auditBtn.disabled = false;
    $statusDot.className = "dot err";
    $statusText.textContent = "Network error";
  }
}

function getRulingEmoji(ruling) {
  switch (ruling) {
    case "VALID": return "✅";
    case "PARTIALLY_VALID": return "⚠️";
    case "INVALID": return "❌";
    default: return "";
  }
}

// ── Download first 3 PDFs ──
async function downloadFirstPdfs() {
  if (guids.length === 0) return;
  const count = Math.min(3, guids.length);
  
  $downloadBtn.disabled = true;
  $downloadBtn.textContent = "⏳ Starting download...";
  $statusDot.className = "dot busy";
  $statusText.textContent = `Downloading ${count} PDFs from NPHIES...`;
  
  try {
    const res = await fetch("/api/download-pdfs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ limit: count }),
    });
    
    const data = await res.json();
    
    if (data.error) {
      alert("Download failed: " + data.error);
      $downloadBtn.textContent = "📥 Retry Download";
      $downloadBtn.disabled = false;
      $statusDot.className = "dot err";
      $statusText.textContent = "Download failed";
      return;
    }
    
    $downloadBtn.textContent = `🔄 Downloading ${count} PDFs...`;
    $downloadBtn.disabled = true;
    $statusDot.className = "dot busy";
    $statusText.textContent = `Download running (PID: ${data.pid}). Check browser for OTP.`;
    
    // Poll for completion
    pollDownloadStatus();
  } catch (e) {
    $downloadBtn.textContent = "📥 Retry Download";
    $downloadBtn.disabled = false;
    $statusDot.className = "dot err";
    $statusText.textContent = "Download failed";
  }
}

async function pollDownloadStatus() {
  let attempts = 0;
  const check = async () => {
    try {
      const res = await fetch("/api/status");
      const data = await res.json();
      
      // Check if new PDFs appeared in downloads
      const totalDownloaded = data.total || 0;
      $statusText.textContent = `Downloading... (${totalDownloaded} PDFs so far)`;
      
      if (attempts < 60) { // Poll for up to 5 min
        attempts++;
        setTimeout(check, 5000);
      } else {
        $downloadBtn.textContent = "📥 Download First 3 PDFs";
        $downloadBtn.disabled = false;
        $statusDot.className = "dot ok";
        $statusText.textContent = "Download timed out — check terminal";
      }
    } catch {
      $downloadBtn.textContent = "📥 Download First 3 PDFs";
      $downloadBtn.disabled = false;
    }
  };
  setTimeout(check, 3000);
}
