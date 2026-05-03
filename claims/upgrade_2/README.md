# NPHIES Claims Audit v2.0

> Node.js / TypeScript rewrite of the Python CLAIMS audit automation tool.
> Built for auditing NPHIES insurance claims — Excel ingestion → portal verification → PDF analysis → enriched CSV output.

## Status

| Component | Status | Notes |
|---|---|---|
| Excel parser | ✅ Working | 3,925 rows parsed correctly with dynamic column mapping (Arabic + English headers) |
| Browser launch | ✅ Working | Playwright Chromium on ARM64 Linux; Mac support via bundled Chromium |
| SSO login (username/password) | ✅ Working | Auto-fills credentials on `sso.nphies.sa` Keycloak form |
| OTP step | ✅ Prompt works | Terminal prompts `Enter NPHIES OTP:` — user types code from phone. Login completion past OTP needs live verification on Mac |
| Bundle search | ⚠️ Incomplete | Search UI selectors need live verification after successful login. The portal loads a speedometer animation; the actual search form (mat-select, specifier inputs) was not reachable because login did not fully complete during testing |
| PDF download + analysis | ⚠️ Written, untested | `downloadAndAnalyzeAttachments` method exists, wired into orchestrator, but never exercised because login/search didn't complete |
| Medical justification rules | ✅ Implemented | Service category + ICD-10 + item code validation logic in `src/validators/medical.ts` |
| Decision engine | ✅ Implemented | Combines NPHIES status, medical rules, PDF analysis into APPROVED / REJECTED / PENDING |
| CSV output | ✅ Working | 28 columns including NPHIES data, PDF findings, medical status, final decision |
| DeepSeek PDF analysis | ⚠️ Configured, untested | API key in `.env` — DeepSeek-V3 for text extraction, DeepSeek-OCR fallback for scanned PDFs |

### What works right now
- Parses Excel files with any mix of Arabic/English column headers
- Auto-detects columns in 2 passes (exact match → partial match)
- Deduplicates by Bundle ID (one NPHIES lookup per bundle, cached for all line items)
- Launches headless Chromium, navigates to NPHIES viewer → SSO redirect
- Auto-fills username + password on the Keycloak SSO login form
- Detects OTP field (`input#totp` / `input[name='otp-number']`) and prompts user in terminal
- Generates CSV output even in dry-run mode (28 columns, BOM for Excel compatibility)
- TypeScript compiles cleanly with zero errors

### What still needs to be done
1. **Complete login flow on Mac** — After OTP entry, verify the page redirects to `viewer.nphies.sa/LightFHIR/tracking/claim` (not stuck on SSO). May need to increase wait times or handle a second redirect.
2. **Discover search UI selectors** — Once logged in, the portal shows a claim search interface with Angular Material (`mat-select`, `mat-option`, input fields). Current selectors are educated guesses from the Python original and may not match the live portal. The search page currently shows a loading speedometer animation.
3. **Test PDF download + DeepSeek analysis** — Requires a DeepSeek API key in `.env`. The `pdf-parse` library extracts text; DeepSeek-V3 analyzes it for diagnoses, procedures, medications.
4. **Handle rate limiting / CAPTCHAs** — NPHIES may throttle automated requests. The rate limiter is configured at 8 req/min but may need adjustment.

---

## Architecture

```
upgrade_2/
├── src/
│   ├── index.ts              # CLI entry point (commander)
│   ├── orchestrator.ts       # Pipeline coordinator: Excel → NPHIES → PDF → Medical → CSV
│   ├── config.ts             # Portal URLs, selectors, DeepSeek config, rate limits
│   ├── types.ts              # Zod schemas: NPHIESResult, PDFAnalysisResult, EnrichedClaim
│   ├── logger.ts             # Pino logger (console + file)
│   ├── rate-limiter.ts       # Bottleneck rate limiter for NPHIES requests
│   ├── csv-output.ts         # Fast-CSV writer with 28-column output
│   ├── pdf-reader.ts         # pdf-parse + DeepSeek API integration
│   ├── excel/
│   │   ├── parser.ts         # ExcelJS streaming parser with 1-indexed column mapping
│   │   └── column-map.ts     # Dynamic header detection (Arabic + English)
│   └── validators/
│       ├── nphies.ts         # Playwright automation: SSO login, OTP prompt, bundle search, PDF download
│       └── medical.ts        # Medical justification rules (ICD-10, service category, amounts)
├── .env                      # Credentials (DO NOT COMMIT)
├── .env.example              # Template for .env
├── setup.sh                  # Mac setup: npm install → playwright install → build
├── run.sh                    # Mac runner: passes args to built Node.js app
├── package.json
└── tsconfig.json
```

---

## Pipeline Flow

```
┌──────────────┐
│  Excel File  │  (.xlsx with claim rows)
└──────┬───────┘
       │  [1/5] Parse with ExcelJS
       │  Dynamic column mapping (Arabic ↔ English)
       │  Deduplicate by Bundle_ID
       ▼
┌──────────────┐
│  Claim Rows  │  3,925 rows → 230 unique bundles
└──────┬───────┘
       │  [2/5] Launch Chromium browser
       │  Navigate to viewer.nphies.sa
       ▼
┌──────────────┐
│  SSO Login   │  Auto-fill username + password on Keycloak
│              │  Detect OTP field → prompt user in terminal
│              │  User types OTP → submit
│              │  Wait for redirect to viewer.nphies.sa
└──────┬───────┘
       │  [3/5] For each unique bundle:
       │  Navigate to tracking/claim page
       │  Set date range → "Last 6 months"
       │  Add specifier → type = "Bundle ID"
       │  Enter bundle ID → click Search
       ▼
┌──────────────┐
│  NPHIES      │  FOUND / NOT_FOUND / ERROR
│  Lookup      │  Extract: admission date, discharge date,
│              │  file number, coverage status, attachments count
└──────┬───────┘
       │  [4/5] For FOUND bundles (if --skip-pdf not set):
       │  Click "Show More" → "Supporting" tab
       │  Download attachment PDFs
       │  Analyze with DeepSeek API:
       │    - Diagnoses / ICD-10 codes
       │    - Procedures
       │    - Medications
       │    - Patient name
└──────┬───────┘
       │  [5/5] Merge all results per row:
       │  - NPHIES status + dates
       │  - PDF analysis findings
       │  - Medical justification rules
       │  - Final decision (APPROVED / REJECTED / PENDING)
       ▼
┌──────────────┐
│  CSV Output  │  28 columns, BOM-encoded
│  (output/)   │  AUDITED_<filename>_<timestamp>.csv
└──────────────┘
```

---

## Setup (Mac)

### Prerequisites
- **Node.js 20+** — Check with `node -v`
- **npm** — Comes with Node.js

### Install

```bash
chmod +x setup.sh run.sh
./setup.sh
```

Or manually:

```bash
npm install
npx playwright install
npm run build
```

### Configure `.env`

Edit `.env` with your credentials (already pre-filled if you copied from `.env.example`):

```env
# NPHIES Portal credentials
NPHIES_USERNAME=your@email.com
NPHIES_PASSWORD=yourpassword

# DeepSeek API (optional — needed for PDF analysis)
DEEPSEEK_API_KEY=sk-...
DEEPSEEK_MODEL=deepseek-chat

# DeepSeek OCR (optional — fallback for scanned PDFs)
DEEPSEEK_OCR_API_KEY=
DEEPSEEK_OCR_URL=https://api.deepsee-ocr.ai/v1/ocr

# Rate limiting
NPHIES_RATE_LIMIT=8

# Retry config
MAX_RETRIES=3
RETRY_BACKOFF_MS=2000
```

---

## Usage

### Basic run

```bash
./run.sh /path/to/claims.xlsx
```

### Using sample files (included in `data/`)

```bash
./run.sh data/1013126-393323.xlsx
./run.sh data/1013126-393323.xlsx --limit 5 --skip-pdf
./run.sh data/1013126-393323.xlsx --dry-run
```

### With options

```bash
# Process only first 5 bundles (faster for testing)
./run.sh /path/to/claims.xlsx --limit 5

# Skip PDF downloads (faster, no DeepSeek needed)
./run.sh /path/to/claims.xlsx --skip-pdf

# Dry run (no NPHIES portal access, CSV from Excel data only)
./run.sh /path/to/claims.xlsx --dry-run

# Combine options
./run.sh /path/to/claims.xlsx --limit 3 --skip-pdf
```

### OTP Flow

When running live (not `--dry-run`), the script will:
1. Open headless browser → navigate to NPHIES viewer
2. Auto-fill username + password → submit
3. Detect OTP field → print `Enter NPHIES OTP: ` in terminal
4. **You type the 6-digit code from your phone/email and press Enter**
5. Script continues automatically

### Output

CSV files are written to `output/` directory:
```
output/AUDITED_1013126-393323_2026-05-03T15-17-45.csv
```

### CSV Columns (28 total)

| Column | Source | Description |
|---|---|---|
| `Bundle_ID` | Excel | NPHIES bundle identifier (primary key) |
| `National_ID` | Excel | Patient national ID / Iqama |
| `Provider` | Excel | Healthcare provider name |
| `Service_Category` | Excel | Nphies_Item / service type |
| `Item_Code` | Excel | NPHIES item code |
| `Item_Description` | Excel | Item_Desc |
| `Qty_Claimed` | Excel | Quantity claimed |
| `Qty_Approved` | Excel | Quantity approved |
| `Net_Approved` | Excel | Net approved amount |
| `ICD10_Code` | Excel | Diagnosis code |
| `Original_Admission_Date` | Excel | From Excel |
| `Original_Discharge_Date` | Excel | From Excel |
| `NPHIES_Status` | NPHIES portal | FOUND / NOT_FOUND / ERROR / PENDING |
| `NPHIES_Admission_Date` | NPHIES portal | From claim details |
| `NPHIES_Discharge_Date` | NPHIES portal | From claim details |
| `NPHIES_File_Number` | NPHIES portal | File reference number |
| `NPHIES_Coverage_Active` | NPHIES portal | Yes / No / Unknown / N/A |
| `NPHIES_Approval_Number` | NPHIES portal | Approval reference |
| `NPHIES_Attachments_Count` | NPHIES portal | Number of attachments |
| `PDF_Diagnoses` | DeepSeek analysis | Comma-separated diagnoses from PDFs |
| `PDF_Procedures` | DeepSeek analysis | Comma-separated procedures from PDFs |
| `PDF_Medications` | DeepSeek analysis | Comma-separated medications from PDFs |
| `PDF_Patient_Name` | DeepSeek analysis | Patient name extracted from PDFs |
| `PDF_Status` | PDF module | Summary: "X parsed, Y errors (Z total)" or "No PDFs" |
| `Medical_Justification_Status` | Medical rules | VALID / PARTIALLY_VALID / INVALID |
| `Medical_Justification_Notes` | Medical rules | Explanation of medical decision |
| `Final_Decision` | Decision engine | APPROVED / REJECTED / PENDING |
| `Decision_Reason` | Decision engine | Human-readable reason for decision |

---

## Project Structure (File-by-File)

### `src/index.ts` — CLI Entry Point
- Uses `commander` for argument parsing
- Flags: `--excel` (required), `--headless`, `--dry-run`, `--skip-pdf`, `--limit <n>`
- Validates Excel file exists before launching
- Instantiates `Orchestrator` and calls `run()`

### `src/orchestrator.ts` — Pipeline Coordinator
- **Stage 1:** Parse Excel → deduplicate by Bundle ID → optional limit
- **Stage 2:** Launch Playwright browser
- **Stage 3:** Login to NPHIES (SSO → OTP prompt)
- **Stage 4:** For each bundle: search on NPHIES portal → cache results → download/analyze PDFs
- **Stage 5:** Merge NPHIES + PDF + medical results → generate CSV
- Contains `_decide()` method: combines all signals into APPROVED/REJECTED/PENDING
- Contains `_summarizePdfs()`: aggregates PDF analysis across all attachments per bundle

### `src/config.ts` — Configuration
- Portal URLs: SSO, viewer, community portal
- CSS selectors for login form, search UI, attachment download
- DeepSeek API config (model, max tokens, analysis prompt)
- Rate limiting: 8 requests/minute for NPHIES
- Browser config: headless, viewport, user agent, slowMo

### `src/types.ts` — Type Definitions (Zod)
- `NPHIESResult`: Portal lookup result (status, dates, coverage, attachments)
- `PDFAnalysisResult`: Parsed PDF content (diagnoses, procedures, meds, patient info)
- `MedicalJustificationResult`: Medical rule evaluation
- `EnrichedClaim`: Final row with all 28 fields
- `ClaimRow`: Parsed Excel row
- `AuditStats`: Summary statistics for CSV footer

### `src/excel/parser.ts` — Excel Parser
- Uses ExcelJS streaming reader (memory-efficient for large files)
- 2-pass column detection: exact match → partial match
- Maps Arabic and English column names to normalized fields
- 0→1 index fix for Excel row numbers
- Groups rows by Bundle ID for deduplication

### `src/excel/column-map.ts` — Dynamic Column Mapper
- Maintains dictionaries of Arabic and English column name variations
- Handles common NPHIES Excel formats
- Maps source columns to internal field names

### `src/validators/nphies.ts` — NPHIES Portal Automation
- Playwright browser automation
- `launch()`: Start Chromium with anti-detection flags
- `login()`: Navigate to viewer → SSO redirect → auto-fill credentials → detect OTP field → prompt user → wait for redirect
- `searchByBundleId()`: Navigate to tracking/claim → set date range → add specifier → enter bundle ID → search → extract results
- `downloadAndAnalyzeAttachments()`: Click "Show More" → "Supporting" tab → download PDFs → analyze with DeepSeek
- In-memory cache for bundle lookups (avoids duplicate API calls)
- Rate-limited via Bottleneck

### `src/validators/medical.ts` — Medical Justification Rules
- Validates service category + ICD-10 + item code combinations
- Checks qty claimed vs qty approved discrepancies
- Validates amounts against service category norms
- Returns: VALID / PARTIALLY_VALID / INVALID with notes

### `src/pdf-reader.ts` — PDF Analysis
- Uses `pdf-parse` (v2) for text extraction from PDFs
- Falls back to DeepSeek-OCR API for scanned/image-based PDFs
- Sends extracted text to DeepSeek-V3 with structured prompt
- Returns: diagnoses, procedures, medications, patient name, dates

### `src/csv-output.ts` — CSV Writer
- Uses `@fast-csv/format` for streaming output
- BOM-prefixed for Excel compatibility
- 28 columns with descriptive headers
- Prints summary statistics on completion

### `src/logger.ts` — Logging
- Pino logger with pretty-print for console
- File logging to `logs/` directory
- Levels: debug, info, warn, error

### `src/rate-limiter.ts` — Rate Limiter
- Bottleneck-based rate limiter
- Configurable requests per minute
- Prevents NPHIES portal throttling

---

## Decision Engine Logic

The `_decide()` method in `orchestrator.ts` combines three signals:

1. **NPHIES Status**
   - NOT_FOUND → REJECTED
   - ERROR → PENDING
   - Coverage inactive → REJECTED

2. **Medical Justification**
   - INVALID → REJECTED
   - PARTIALLY_VALID → PENDING (if not already REJECTED)

3. **PDF Analysis** (informational, currently logged but not factored into decision)

Default: APPROVED (only downgraded if a signal indicates a problem)

---

## Known Issues & TODOs

### Critical (blocks full pipeline)
- [ ] **Post-login redirect** — After OTP submission, the page sometimes stays on `sso.nphies.sa` instead of redirecting to `viewer.nphies.sa`. May need to wait longer or navigate explicitly.
- [ ] **Search UI selectors** — The post-login search page shows a loading animation. The `mat-select`, specifier input, and search button selectors from the Python version may not match the current Angular version of the portal. Needs live inspection after login.
- [ ] **OTP is time-sensitive** — Each OTP expires quickly. The debug flow that triggers OTP then waits 120s often results in expired codes. The production flow (prompt → immediate submit) should work.

### Medium priority
- [ ] **DeepSeek API key** — Not yet tested with a valid key. The code is written but untested end-to-end.
- [ ] **PDF download flow** — The "Show More" button and "Supporting" tab selectors need verification on a live claim that has attachments.
- [ ] **Error recovery** — If a single bundle search fails, the current code catches it and marks that bundle as ERROR. No retry is implemented at the search level.
- [ ] **Session persistence** — If the NPHIES session expires during a long run, there's no auto-relogin.

### Low priority
- [ ] **Parallel bundle searches** — Currently sequential. Could be parallelized with concurrency limits.
- [ ] **Progress bar** — Terminal output is line-by-line. A progress bar would be nicer for large files.
- [ ] **PDF decision weighting** — Currently PDF findings are logged but not factored into the final decision. Could add rules like "no matching diagnosis in PDF → REJECTED".
- [ ] **Configurable selectors** — Move all CSS selectors to a JSON config file for easy tweaking without code changes.

---

## Differences from Python Original

| Feature | Python (`CLAIMS/`) | TypeScript (`upgrade_2/`) |
|---|---|---|
| Portals | NPHIES + IGEME + ICARE + CCHI + TPA | NPHIES only (per user request) |
| Output | Modifies Excel in-place | Writes new CSV to `output/` |
| Login | Manual (user logs in browser, script waits) | Auto-fill credentials + OTP prompt in terminal |
| PDF Analysis | Not implemented | DeepSeek-V3 + OCR fallback |
| Column Mapping | Hardcoded | Dynamic 2-pass detection (Arabic + English) |
| Rate Limiting | `asyncio.sleep()` | Bottleneck library |
| Type Safety | None | Zod runtime validation + TypeScript |
| Decision Engine | Excel formulas | `_decide()` method combining 3 signals |

---

## License

Internal tool — not for public distribution.
