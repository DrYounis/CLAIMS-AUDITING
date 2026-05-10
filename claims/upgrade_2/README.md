# NPHIES Claims Audit v2.0

> Node.js / TypeScript automation bot for auditing NPHIES insurance claims.
> Pipeline: Excel → Portal Login → GUID Search → PDF Download → **AI Medical Review** → Audited Excel Output.

## Status (as of 2026-05-07)

| Component | Status | Notes |
|---|---|---|
| Excel parser | ✅ Working | Dynamic column mapping (Arabic + English headers) |
| Browser launch | ✅ Working | Playwright Chromium with persistent session |
| SSO login | ✅ Working | Auto-fill credentials; `--wet` for browser-only OTP |
| Session persistence | ✅ Working | `./wet.sh` keeps browser open; warm session skips relogin |
| Bundle search | ✅ Working | Date range, specifier, GUID entry, result click — all live-tested |
| PDF download | ✅ Working | Text-based `.pdf` locator finds downloads in Supporting Info tab |
| Medical rules (static) | ✅ Working | Service category + ICD-10 + item code validation |
| AI medical review | ✅ Working | DeepSeek-V3: 5-dimension MOH audit with per-item justification |
| Excel output | ✅ Working | Writes audited `.xlsx` to `output/` with cell updates |
| HTML dump fallback | ✅ Working | Saves `debug-page.html` when PDFs not found |

---

## Quick Start

```bash
# One-command live test (wet mode):
./wet.sh

# AI audit test (offline — no browser needed):
npx tsx test-ai-audit.ts
```

### Environment

```env
# NPHIES Portal
NPHIES_USERNAME=your@email.com
NPHIES_PASSWORD=yourpassword

# OTP: "manual" = enter in browser, "auto" = terminal prompt + Mac Messages fallback
OTP_MODE=manual

# DeepSeek (for AI medical review)
DEEPSEEK_API_KEY=sk-...
DEEPSEEK_MODEL=deepseek-chat
```

---

## Architecture

```
upgrade_2/
├── src/
│   ├── index.ts              # CLI entry (commander): --excel, --wet, --limit, --skip-pdf
│   ├── orchestrator.ts       # Pipeline: Excel → Login → Search → PDF → Medical → Excel output
│   ├── config.ts             # URLs, selectors, DeepSeek, rate limits, browser
│   ├── types.ts              # Zod schemas + interfaces (NPHIESResult, AIReviewResult, ClaimRow...)
│   ├── logger.ts             # Pino: console + file output
│   ├── rate-limiter.ts       # Bottleneck rate limiter
│   ├── pdf-reader.ts         # pdf-parse + DeepSeek text/OCR analysis
│   ├── ai-reviewer.ts        # ★ AI MOH Auditor — 5-dimension claim review via DeepSeek
│   ├── csv-output.ts         # Fast-CSV writer (legacy)
│   ├── excel/
│   │   ├── parser.ts         # ExcelJS streaming parser
│   │   ├── column-map.ts     # Arabic/English header mapping
│   │   └── output-writer.ts  # Writes audit results back to Excel
│   └── validators/
│       ├── nphies.ts         # Playwright: login, search, PDF download
│       └── medical.ts        # Static medical justification rules
├── test-ai-audit.ts          # ★ Standalone AI audit test (offline, no browser)
├── test-ai-review.ts         # Lightweight AI review test
├── wet.sh                    # Quick live test entry point
├── run.sh                    # General runner with --headless default
├── start.sh                  # Hardcoded run for specific file
├── .env / .env.example       # Credentials and config
├── input /                   # Drop PDF + Excel here for AI audit tests
├── output/                   # Audited Excel + AI audit reports
├── downloads/                # PDFs from portal (per GUID folder)
├── PROTOCOLS/                # MOH audit protocol + LOS reference
└── browser-session/          # Persistent Chromium profile (cookies survive restarts)
```

---

## Entry Points

### `./wet.sh` — Quick live test (recommended for daily use)
```bash
./wet.sh
```
- Processes first claim only (`--limit 1`)
- Skips PDF analysis (`--skip-pdf`)
- Visible browser — enter OTP directly in browser
- Browser stays open after run (press Enter to close)
- Session persists: next `./wet.sh` skips login

### `node dist/index.js` — Full pipeline
```bash
node dist/index.js --excel "/path/to/claims.xlsx" --wet
node dist/index.js --excel "/path/to/claims.xlsx" --limit 5 --skip-pdf
node dist/index.js --excel "/path/to/claims.xlsx" --dry-run
```

**CLI flags:**
| Flag | Effect |
|---|---|
| `--excel <path>` | (required) Path to NPHIES Excel claims file |
| `--wet` | Limit 1, skip PDF, visible browser, browser-only OTP |
| `--limit <n>` | Process first N bundles only |
| `--skip-pdf` | Skip downloading/analyzing PDFs |
| `--headless` | Hidden browser (headless mode) |
| `--dry-run` | Parse Excel only, no portal calls |

### `npx tsx test-ai-audit.ts` — AI audit test (offline)
```bash
# Uses files in input / folder:
npx tsx test-ai-audit.ts
```
- Parses Excel → finds GUID rows
- Converts PDF → MD
- Runs 5-dimension AI audit via DeepSeek
- Cross-validates against Excel
- Outputs to `output/output-1/`

---

## AI Medical Review System

The AI reviewer (`src/ai-reviewer.ts`) performs a 5-dimension MOH audit:

```
┌─ 1. EXTRACTION ─── File #, Admission, Discharge, Visa #
├─ 2. MEDICAL ────── Per-item justification with evidence from report
├─ 3. LOS ────────── ER / WARD / ICU / DAY_CASE — justified?
├─ 4. QUANTITY ───── Dosage/units reasonable for stay period?
└─ 5. ADMIN ──────── Dates match? Signatures present?
```

**System prompt role:** Senior MOH auditor in Saudi Arabia, reviewing claims both medically and technically.

**Output type: `AIReviewResult`** (defined in `types.ts`):
```typescript
{
  fileNumber, admissionDate, dischargeDate, visaNumber,
  losDays, losCategory, losJustified,
  justification: "VALID" | "PARTIALLY_VALID" | "INVALID",
  items: [{ itemCode, justified, reason }],
  discrepancies: string[],
  notes, rawResponse
}
```

---

## Login & Session Flow

1. `launch()` — Opens persistent Chromium (cookies in `browser-session/`)
2. **Session pre-check** — If URL already `viewer.nphies.sa`, skip login entirely
3. Navigate → SSO redirect → fill username/password → click login
4. **OTP handled two ways:**
   - `--wet` / `OTP_MODE=manual`: bot waits for you to enter OTP in browser. No terminal prompt.
   - `OTP_MODE=auto`: tries Mac Messages, falls back to terminal prompt
5. Redirect poll — 80 attempts × 1.5s waiting for `viewer.nphies.sa`
6. **Post-run** — Browser stays open; next `./wet.sh` detects warm session

## PDF Download Flow

1. Search GUID → click result row
2. Click "Show More Details" → click "Supporting Info" tab
3. Wait for table render
4. **Text search:** `page.locator('text=.pdf')` — finds any element with `.pdf` in visible text
5. Retry up to 5 times (2s delays) for Angular lazy-loading
6. Click element → capture download event → save to `downloads/<GUID>/`
7. Filename normalization: strips double `.pdf.pdf` from NPHIES server
8. Fallback: saves `debug-page.html` if no PDFs found

---

## Project Files (Quick Reference)

| File | Purpose | Key exports |
|---|---|---|
| `src/index.ts` | CLI entry point | — |
| `src/orchestrator.ts` | Pipeline coordinator | `Orchestrator.run()` |
| `src/config.ts` | All configuration | `config` object |
| `src/types.ts` | Type definitions | `ClaimRow`, `NPHIESResult`, `AIReviewResult`, `AIReviewedItem` |
| `src/ai-reviewer.ts` | AI MOH audit | `reviewDischargeReport(mdPath, claimRows)` |
| `src/pdf-reader.ts` | PDF text extraction | `extractPdfText(path)`, `analyzePdf(path)` |
| `src/validators/nphies.ts` | Portal automation | `NPHIESValidator` class |
| `src/validators/medical.ts` | Static medical rules | `validateMedicalJustification()` |
| `src/excel/parser.ts` | Excel parsing | `parseExcel(path)` |
| `src/excel/output-writer.ts` | Excel output | `writeAuditedExcel()` |
| `src/logger.ts` | Logging | `logger`, `consoleLogger` |
| `src/rate-limiter.ts` | Rate limiting | `createLimiter()` |

---

## Known Issues

- **NPHIES session expires** — server-side timeout ~30 min. Browser stays open but may need relogin.
- **Angular lazy-loading** — Supporting Info table data sometimes loads after initial render. Retry loop handles this.
- **PDF filename double-extension** — NPHIES server sends `.pdf.pdf`; code normalizes to `.pdf`.
- **OTP selectors stale** — The 8-selector hunt is legacy; manual mode uses URL detection instead.

---

## Differences from Python Original

| Feature | Python (`CLAIMS/`) | TypeScript (`upgrade_2/`) |
|---|---|---|
| Portals | NPHIES + IGEME + ICARE + CCHI + TPA | NPHIES only |
| Output | Modifies Excel in-place | Writes audited Excel to `output/` |
| Login | Manual | Auto-fill + manual/browser OTP |
| PDF Analysis | Not implemented | DeepSeek-V3 + OCR fallback |
| AI Medical Audit | Not implemented | 5-dimension MOH review |
| Session | Each run fresh | Persistent context + warm-session detection |
| Column Mapping | Hardcoded | Dynamic 2-pass (Arabic + English) |
| Type Safety | None | Zod + TypeScript strict mode |
