# CCHI Medical Claims AI Auditor
## نظام مراجعة المطالبات الطبية الآلي — وفق سياسة مجلس الضمان الصحي التعاوني

**Updated with Recording 10 Training Rules + 3-Website Automation + n8n Stealth Latency**

---

## 🚀 Quick Start

### 1. Install Dependencies
```bash
pip install -r requirements.txt
playwright install chromium
```

### 2. Setup Folders
```bash
bash setup.sh
# Or manually:
mkdir -p input output output/screenshots
cp .env.example .env
```

### 3. Place Excel Files
- **Hospital Excel**: `input/hospital_claims.xlsx` (NPHIES extract)
- **Audit Template**: `input/audit_template.xlsx` (your audit template)

**Reference Excel files included in this repo:**
| File | Description |
|------|-------------|
| `NPHIES Template 13-08-25.xlsx` | NPHIES standard submission template (Aug 2025) |
| `MOH Final with HIMSS 22052024.xlsx` | MOH price list with HIMSS codes (May 2024) |
| `LOS of common medical procedures Ext.xlsx` | Standard LOS benchmarks per procedure |
| `MOH audit protocol.docx` | MOH official audit protocol reference |

### 4. Configure Credentials
Edit `.env` with your 3 website credentials:
```
CCHI_URL=https://cchi.gov.sa/portal
CCHI_USERNAME=your_username
CCHI_PASSWORD=your_password

NPHIES_URL=https://nphies.sa/claims
NPHIES_USERNAME=your_username
NPHIES_PASSWORD=your_password

TPA_URL=https://tpa-portal.com/claims
TPA_USERNAME=your_username
TPA_PASSWORD=your_password

ANTHROPIC_API_KEY=sk-ant-...
```

### 5. Run Audit
```bash
# Full 3-website audit workflow (recommended)
python nphies_audit_workflow.py

# Single claim auditor with AI brain
python run.py          # Full mode (10 claims, human pacing)
python run.py fast     # Fast mode (5 claims, skip delays)
python run.py test     # Test AI persona only (no portal)

# Excel processing only
python excel_processor.py input/data.xlsx output.json

# Validate configuration
python audit_config.py
```

---

## 📁 File Structure

```
claims/
├── input/
│   ├── hospital_claims.xlsx        # NPHIES extract (place here)
│   └── audit_template.xlsx         # Your audit template (place here)
├── output/
│   ├── filled_template_*.xlsx      # Completed audit template
│   ├── audit_report_*.xlsx         # Full audit report
│   └── screenshots/                # Browser screenshots
│
├── nphies_audit_workflow.py        # ★ Main 3-website workflow
├── auditor_agent.py                # CCHI rules engine + portal automation
├── stealth_brain.py                # Claude AI brain + anti-detection
├── excel_processor.py              # Excel loading, mapping & validation
├── run.py                          # Full system runner (portal+AI)
├── audit_config.py                 # 3-website config (URLs, selectors)
├── config.py                       # Portal & rejection code config
├── n8n_latency_node.js             # n8n stealth latency generator node
│
├── NPHIES Template 13-08-25.xlsx   # Reference: NPHIES submission template
├── MOH Final with HIMSS 22052024.xlsx  # Reference: MOH price list
├── LOS of common medical procedures Ext.xlsx  # Reference: LOS benchmarks
├── MOH audit protocol.docx         # Reference: MOH audit protocol
│
├── .env                            # Credentials (create from .env.example)
├── .env.example                    # Credential template
├── requirements.txt                # Python dependencies
├── setup.sh                        # Initial setup script
└── BUILD_SUMMARY.md                # Build changelog
```

---

## 📋 System Components

### A. 3-Website Audit Workflow (`nphies_audit_workflow.py`) ★
Complete orchestrated workflow — **start here**:
1. **Load Hospital Excel** — NPHIES extract
2. **Load Template Excel** — Your audit template
3. **Compare & Reconcile** — Detect discrepancies between files
4. **Audit on 3 Websites** — CCHI, NPHIES, TPA portals (parallel checks)
5. **Fill Template** — Add website status, discrepancies, final decision
6. **Export Report** — Filled template + complete audit report

**Classes:**
- `DualExcelProcessor` — Loads and compares both Excel files
- `ThreeWebsiteAuditor` — Playwright automation across 3 portals
- `ClaimsAuditWorkflow` — Orchestrates all 5 steps

---

### B. Single Claim Auditor (`run.py` + `auditor_agent.py`)
Real-time claim-by-claim auditing with full AI decision support.

**Classes:**
- `FullAuditSystem` — Integrates portal + rules engine + AI brain
- `ClaimsPortalAutomation` — Browser automation (Playwright + stealth)
- `CCHIPolicyEngine` — CCHI rules engine (Recording 10 rules)
- `HumanBehaviorEngine` — Human pacing, typing, scroll simulation

---

### C. Stealth AI Brain (`stealth_brain.py`)
Claude API integration with anti-detection output processing.

**Classes:**
- `AIAuditBrain` — Calls Claude with stealth auditor persona
- `StealthOutputProcessor` — Removes AI-isms, applies organic typos
- `PacingEngine` — Human work rhythm (5–22 min per claim, afternoon slump)

**Persona:** "Auditor 749, Senior Medical Claims Auditor, 15 yrs experience"
- Outputs ONLY rejection codes (`RJ-MN-01`, etc.) or `APPROVED`
- Never writes free-text — mimics dropdown-based claim systems

---

### D. Excel Processor (`excel_processor.py`)
Data preparation per Recording 10 specifications.

**Features:**
- Arabic/English bilingual header detection
- Date format standardization → `DD/MM/YYYY` (slash, not dash)
- Numeric parsing including Arabic numerals (٠١٢...)
- Special paste formatting (text columns, leading zeros preserved)
- Medication cost flagging (> 350 SAR)
- LOS > 30 days warning

**Required NPHIES Excel Columns:**
| Standard Name | Arabic |
|---|---|
| Procedure Number | الإجراء رقم |
| Provider Name | اسم مقدم الخدمة |
| Organization Number | رقم المنشأة |
| Encounter Period Start | فترة اللقاء من |
| Encounter Period End | فترة اللقاء إلى |
| Item Type / Code / Description | نوع/كود/وصف البند |
| Quantity / Unit Price / Total | الكمية / سعر الوحدة / الإجمالي |
| Diagnosis Code | كود التشخيص |
| Service Category | فئة الخدمة |

---

### E. n8n Stealth Latency Node (`n8n_latency_node.js`)
JavaScript function node for **n8n workflow automation** — generates
human-realistic processing delays to prevent automated pattern detection.

**Logic:**
- Base delay: **5 minutes**
- 8% chance of "distraction spike": **15–30 minutes**
- Standard variance: ±1–3 minutes
- Afternoon slump (14:00–16:00): delay × 1.4

**Usage in n8n:** Add as a "Function" node before any claim submission step.
Output: `{ delay_ms: <number>, timestamp: <ISO string> }`

---

## 🌐 3-Website Configuration

Edit `audit_config.py` to configure websites. Uses env vars from `.env`:

```python
WEBSITES = {
    "cchi":   { "url": os.getenv("CCHI_URL"),   "credentials": {...} },
    "nphies": { "url": os.getenv("NPHIES_URL"), "credentials": {...} },
    "tpa":    { "url": os.getenv("TPA_URL"),    "credentials": {...} },
}
```

### Finding Selectors
1. Open website in Chrome
2. Right-click on field → **Inspect**
3. Copy the `id` or `class` attribute
4. Update in `audit_config.py` under `selectors`

---

## 📊 Audit Rules (Recording 10 Training)

All rules are implemented in `CCHIPolicyEngine.audit_claim()` in `auditor_agent.py`.

### 1. ICU/ER Admission Validation
- **ICU services** require explicit ICU approval on system
- Without ICU approval → reject all ICU charges (`RJ-ICU-01`)
- **ER services** with only accommodation approval → exclude ER charges (`RJ-ICU-02`)
- Patient admitted through ER then transferred to inpatient: approve ER services, reject accommodation duplicate

### 2. Accommodation Days Limit (30-Day Rule)
- Standard maximum: **30 days** per admission
- Exception: continuous extension approval allows full days beyond 30
- Excess days (days 31+) flagged unless extension approval exists
- **Acute/sub-acute cases**: the 30-day cap still applies per standard; exceptions require documented extension
- F.2 vs F.4 classification: F.2 = patient on mechanical ventilation (ICU indicator), F.4 = intubated, from Day 31+ billing

### 3. Medication Exclusion (> 350 SAR Rule)
- Any single ampoule/vial with unit price **> 350 SAR** is **excluded** from accommodation billing
- High-cost medications are billed **separately** from daily accommodation rate
- Rule applies per **single dose** (ampule/vial), not cumulative
- Three exclusion layers: per-dose > 350 SAR, per-day accumulation (some exceptions), special exemption drugs
- Code: `RJ-MED-01`

### 4. Package vs Price List Logic ★ (Key Rule)
**Search order: Package first → Price List second**

| Scenario | Payment |
|----------|---------|
| Service found in **Package** | Use package price (100%) |
| Service in **Price List only** | Hospital gets **80%** of price list |
| Service in **neither** | Cannot bill (request rejection) |

- If hospital has multiple packages (A, B): search first in A, then B
- OR code (`1001–1004`) and anesthesia room price are **separate** from procedure price
- Code: `RJ-PKG-01`

### 5. OR Code Selection (~25% Rule)
OR rooms are billed with 4 standard codes covering anesthesia + operating room:

| Code | Procedure Cost Range | Type |
|------|---------------------|------|
| 1001 | 0 – 1,000 SAR | Minor procedure |
| 1002 | 1,000 – 3,000 SAR | Small surgery |
| 1003 | 3,000 – 7,000 SAR | Medium surgery |
| 1004 | 7,000+ SAR | Major surgery |

- OR code should be **~25%** of the procedure cost in the price list
- Hospital selects from these 4 codes — auditor validates appropriateness
- Code: `RJ-OR-01`

### 6. Multiple Procedures Discount (Same Session)
When multiple procedures are performed in the **same operating room session**:

| Procedure # | Hospital Receives |
|-------------|-----------------|
| 1st (most expensive) | **100%** |
| 2nd | **50%** |
| 3rd and beyond | **25%** (75% discount) |

- **One OR code only** per session (not per procedure)
- OR code is charged for the highest-cost procedure only
- If all procedures are in package: package pricing applies per above schedule
- If all procedures are in price list: 80% price list rule applies per above schedule
- Mixed (some package, some price list): apply correct pricing per each
- Code: `RJ-MP-01`

### 7. CT/MRI within ER Visit
- If CT/MRI performed **within** an ER visit:
  - **Approve:** CT/MRI and related radiology services
  - **Reject:** ER consultation fees, injections, room charges (`RJ-ER-01`)
- ER visit with only CT/MRI = radiology claim, not ER admission

### 8. Services Excluded from Accommodation Billing
These services are **always billed separately** — never included in daily room rate:

| Excluded Service | Notes |
|-----------------|-------|
| CT / MRI | Radiology — separate code |
| X-Ray | Includes contrast X-ray |
| Lab / Blood Tests | Cross-match test esp. pre-surgery |
| Consultation | Any specialist consultation |
| ER Room | Emergency room fees |
| Ambulance | Transport code |
| Isolation | Special room surcharge |
| High-cost Medications | > 350 SAR per dose |
| ICU without approval | Requires explicit ICU auth |

> **Isolation Note:** Isolation rooms (e.g., COVID-era) are excluded from standard accommodation. Use ICU code `K1004` for isolation with ICU-level care, or document isolation separately under correct code.

### 9. ER Admission → Inpatient Transfer Rules
- Patient arrives ER → approved for inpatient admission:
  - Approve: ER services rendered
  - Approve: Inpatient accommodation from transfer date
- Approved for ER only but hospital bills inpatient:
  - Reject inpatient accommodation (`RJ-ICU-02`)
- System approval check: Always verify what approval was granted (ER only vs. Admission)

### 10. Pre-Authorization Requirements
- Procedures listed in `PRE_AUTH_REQUIRED_CPT` (high-value) require PA number
- No PA number + required procedure → reject (`MISSING_PRE_AUTH`)
- Always document clinical deterioration for ICU level of care (`RJ-MN-04`)

### 11. Medical Necessity (Chapter 4 CCHI)
- Diagnosis must clinically support the service level billed
- Outpatient (`OP`) vs. Inpatient (`IP`) classification must match diagnosis
- Mental health: annual limit of 10 sessions per policy year
- High-value claims (> 50,000 SAR): flag for secondary medical director review

---

## 🔐 CCHI Rejection Codes (Recording 10)

| Code | Description |
|------|-------------|
| `RJ-MN-01` | Services exceed CCHI chapter 4 benefit limits |
| `RJ-MN-02` | Diagnosis does not support inpatient admission |
| `RJ-MN-03` | Procedure/service is cosmetic or not covered |
| `RJ-MN-04` | Lack of clinical deterioration for current level of care |
| `RJ-MN-05` | High-value service requires secondary review |
| `RJ-ICU-01` | ICU services without ICU approval |
| `RJ-ICU-02` | ER services claimed but only accommodation approved |
| `RJ-ER-01` | CT/MRI within ER; consultation/injection excluded |
| `RJ-MED-01` | High-cost medication (>350 SAR/dose) excluded from accommodation |
| `RJ-PKG-01` | Service not in package; 80% price list rule applies |
| `RJ-OR-01` | Incorrect OR code selection |
| `RJ-MP-01` | Multiple procedure discount not applied |
| `RJ-EXT-01` | Accommodation exceeds 30 days without extension approval |

---

## 🏗️ Architecture Overview

```
nphies_audit_workflow.py (Main Entry)
  └── ClaimsAuditWorkflow
        ├── DualExcelProcessor      ← Hospital Excel + Audit Template
        └── ThreeWebsiteAuditor     ← Playwright across CCHI, NPHIES, TPA

run.py (Single Claim Entry)
  └── FullAuditSystem
        ├── ClaimsPortalAutomation  ← HumanBehaviorEngine + CCHIPolicyEngine
        └── AIAuditBrain            ← Claude API + StealthOutputProcessor
              └── PacingEngine      ← Human work rhythm simulator

n8n_latency_node.js (n8n Integration)
  └── Generates delay_ms for stealth submission pacing
```

---

## 🤖 Human Behavior Anti-Detection Features

| Feature | Detail |
|---------|--------|
| Typing speed | 4–9 chars/sec with micro-pauses |
| Between claims | 8–35 sec natural delays (+ 8% long break) |
| n8n latency | 5 min base, 8% spike to 15–30 min |
| Afternoon slump | ×1.4 delay from 14:00–16:00 |
| Pacing engine | 5–22 min per claim (simple→complex) |
| Comment variation | 5+ phrasings per decision type |
| Output sanitization | Removes AI-isms, zero-width chars, HTML |
| Organic imperfections | 3% typo/period-drop rate |
| Slash dates | Always `DD/MM/YYYY` not `DD-MM-YYYY` |
| Browser fingerprint | `playwright-stealth` removes automation signals |
| Scroll behavior | Random scroll steps `(2–5)` with reading pauses |

---

## ⚙️ Configuration Options

### audit_config.py — Main Config
```python
AUDIT_RULES = {
    "max_claims": 50,           # 0 = unlimited
    "delay_between_claims": 2,  # seconds
    "take_screenshots": True,
    "amount_tolerance": 0.01,   # SAR tolerance for amount comparison
}

BROWSER_CONFIG = {
    "headless": False,  # True = background
    "slow_mo": 100,     # Debug mode (ms)
    "timeout": 30000,   # Page load timeout (ms)
}
```

### Enable/Disable Websites
```python
WEBSITES = {
    "cchi":   { "enabled": True  },
    "nphies": { "enabled": True  },
    "tpa":    { "enabled": False },  # Skip TPA portal
}
```

### config.py — Rejection Codes & Portal Selectors
Update CSS selectors here if portal HTML changes.
Rejection codes are pre-loaded per Recording 10.

---

## 🐛 Troubleshooting

| Problem | Solution |
|---------|----------|
| Selectors not found | Update CSS selectors in `audit_config.py` — use Chrome DevTools |
| Login failed | Check credentials in `.env`, verify portal URL format |
| Excel not found | Place files in `input/` folder, exact filenames |
| `anthropic` not installed | `pip install anthropic` |
| Playwright not installed | `pip install playwright && playwright install chromium` |
| `pandas` not installed | `pip install pandas openpyxl` |
| n8n node error | Ensure n8n Function node mode is set to "Run Once for Each Item" |

---

## 🔐 Security

- **Never commit `.env`** — contains all credentials (already in `.gitignore`)
- Credentials loaded from environment variables only
- `input/` and `output/` folders excluded from git
- Screenshots optional (`take_screenshots: False` to disable)
- `roleplay_mode: True` = dry run — no actual portal submissions

---

## 📖 Reference Files

| File | Purpose |
|------|---------|
| `NPHIES Template 13-08-25.xlsx` | Official NPHIES submission format — use as template basis |
| `MOH Final with HIMSS 22052024.xlsx` | MOH price list — used for package vs price list comparisons |
| `LOS of common medical procedures Ext.xlsx` | LOS benchmarks — cross-reference for accommodation day audits |
| `MOH audit protocol.docx` | Official audit steps and decision criteria |
| `SETUP_GUIDE.md` | Detailed setup walkthrough |
| `BUILD_SUMMARY.md` | Version history and build changelog |
| `Recording 10 transcript.txt` | Raw audio transcript (training session) |

---

## 📚 Training Source

**Recording 10:** CCHI Claims Audit Training Session
Covers:
- Accommodation days limit (30-day rule + F.2/F.4 classification)
- Package vs price list pricing (search order + 80% rule)
- OR code selection (4 codes, ~25% of procedure cost)
- Multiple procedure discounts (100% / 50% / 25%)
- Medication exclusions (> 350 SAR per dose, 3 exclusion rules)
- Services excluded from accommodation (CT, MRI, Lab, ER Room, Isolation, Ambulance)
- ICU/ER validation and transfer rules
- ER + CT/MRI within same visit
- Pre-authorization verification
- NPHIES Excel column mapping and data preparation

---

## 🔧 Customization

| Task | Where |
|------|-------|
| Add policy rules | `CCHIPolicyEngine.audit_claim()` in `auditor_agent.py` |
| Add rejection codes | `REJECTION_CODES` dict in `config.py` |
| Change comment styles | `HumanBehaviorEngine.vary_comment_style()` |
| Adjust typing speed | `TYPING_SPEED_MIN/MAX` in `HumanBehaviorEngine` |
| Adjust claim pacing | `BETWEEN_CLAIMS_DELAY` in `HumanBehaviorEngine` |
| Change AI pacing | `RELEASE_DELAYS` in `PacingEngine` (`stealth_brain.py`) |
| Update AI model | `self.model` in `AIAuditBrain.__init__()` |
| Add website | `WEBSITES` dict in `audit_config.py` |

---

## Notes
- Set `headless: False` during initial setup to visually verify selectors
- Set `headless: True` for background production operation
- Logs printed to console with timestamps (format: `[HH:MM:SS]`)
- `roleplay_mode: True` = dry run, no portal changes submitted
- All dollar amounts in **SAR (Saudi Riyals)**
