# Claims Audit Automation — Setup & Usage

## Prerequisites

Python 3.9+ required.

## Install dependencies

```bash
pip install playwright openpyxl pandas
playwright install chromium
```

## Run

```bash
python audit_automation.py
```

You will be prompted for:
1. Path to your Excel file
2. IGEME username and password
3. NPHIES username and password

## What it does

### Per row (fully automated):
- **IGEME**: Logs in, searches by National ID, finds the correct visa for the Claim Month
- **NPHIES**: Logs in, searches by Visa #, extracts admission date, patient name, claim status, net amount
- **Comparison**: Detects admission date mismatches and flags/corrects them
- **Decision**: PASS / FLAGGED / FAIL with detailed comments

### Output file:
`AUDITED_<your_filename>.xlsx` saved in the same folder as your input.

### New columns added:
| Column | Description |
|--------|-------------|
| IGEME_Found_Visa | Visa # retrieved from IGEME |
| NAPHIS_Actual_Admission_Date | Admission date from NPHIES encounter |
| Date_Corrected | Yes/No |
| Original_Admission_Date | Preserved original value |
| NAPHIS_Patient_Name | Patient name from NPHIES |
| NAPHIS_Claim_Status | approved / finished / pended / etc. |
| Service_Valid | Yes / No / Unknown |
| Final_Decision | PASS / FLAGGED / FAIL |
| Audit_Comments | Detailed reason |

### Row colours:
- 🟢 Green = PASS
- 🟡 Yellow = FLAGGED (dates corrected or minor mismatch)
- 🔴 Red = FAIL

### "Audit_Summary" sheet:
- Total count
- PASS / FLAGGED / FAIL breakdown
- Dates corrected count
- Missing visas filled count
- Top 3 failure reasons

## Screenshots
Any browser error triggers a screenshot saved to `./screenshots/`

## Notes
- Browser runs in **headed mode** — you can watch it work
- Credentials are entered at runtime and never saved
- If IGEME uses Oracle Forms Java applet login, the script uses keyboard fallback automatically
