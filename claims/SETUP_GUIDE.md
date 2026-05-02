# 3-Website Claims Audit Setup Guide
## دليل إعداد نظام المراجعة الآلي لـ 3 مواقع

---

## 📋 Overview / نظرة عامة

This system automates the audit workflow:
1. **Hospital Excel** (from NPHIES) → Load claim data
2. **Audit Template** → Your template to fill
3. **3 Websites** → Verify claims on CCHI, NPHIES, and TPA portals

---

## 🚀 Quick Start

### Step 1: Install Dependencies
```bash
pip install -r requirements.txt
```

### Step 2: Create Required Folders
```bash
mkdir -p input output
```

### Step 3: Place Your Excel Files
- **Hospital Excel**: Put in `input/hospital_claims.xlsx`
  - This is the file you receive from the hospital (extracted from NPHIES)
  
- **Audit Template**: Put in `input/audit_template.xlsx`
  - This is your template that will be filled with audit results

### Step 4: Configure Credentials

**Option A: Using .env file (Recommended)**
```bash
cp .env.example .env
```
Then edit `.env` with your actual credentials:
```
CCHI_USERNAME=your_username
CCHI_PASSWORD=your_password

NPHIES_USERNAME=your_username
NPHIES_PASSWORD=your_password

TPA_USERNAME=your_username
TPA_PASSWORD=your_password
```

**Option B: Edit config.py directly**
Open `audit_config.py` and update the `WEBSITES` dictionary.

### Step 5: Configure Website Selectors

**IMPORTANT:** You must update the CSS selectors in `audit_config.py` to match your actual websites.

**How to find selectors:**
1. Open the website in Chrome
2. Right-click on the username field → **Inspect**
3. Look for `id="username"` → selector is `"#username"`
4. Look for `class="login-btn"` → selector is `".login-btn"`

Update these in `audit_config.py`:
```python
"selectors": {
    "username_field": "#username",  # Update this
    "password_field": "#password",  # Update this
    "login_button": "#btn-login",   # Update this
    "search_field": "#search",      # Update this
    "result_table": ".results",     # Update this
}
```

### Step 6: Run the Audit
```bash
python nphies_audit_workflow.py
```

---

## 📁 File Structure

```
claims/
├── input/
│   ├── hospital_claims.xlsx    # From hospital (NPHIES extract)
│   └── audit_template.xlsx     # Your template to fill
├── output/
│   ├── filled_template_YYYYMMDD_HHMMSS.xlsx  # Filled template
│   ├── audit_report_YYYYMMDD_HHMMSS.xlsx     # Full audit report
│   └── screenshots/            # Website screenshots (optional)
├── nphies_audit_workflow.py    # Main audit script
├── audit_config.py             # Configuration (update this)
├── excel_processor.py          # Excel processing utilities
├── .env                        # Your credentials (create this)
└── .env.example                # Template for .env
```

---

## 🔧 Configuration Options

### Enable/Disable Websites
In `audit_config.py`, set:
```python
"cchi": {
    "enabled": True,  # Set False to skip CCHI
    ...
}
```

### Adjust Audit Rules
```python
AUDIT_RULES = {
    "max_claims": 50,           # Max claims per run (0 = unlimited)
    "delay_between_claims": 2,  # Seconds between claims
    "amount_tolerance": 0.01,   # SAR tolerance for amount comparison
    "take_screenshots": True,   # Save screenshots
}
```

### Browser Settings
```python
BROWSER_CONFIG = {
    "headless": False,  # True = run in background
    "slow_mo": 100,     # Slow down for debugging (ms)
}
```

---

## 📊 Excel File Requirements

### Hospital Excel (NPHIES Extract)
Should contain these columns (Arabic or English):
- Claim Number / رقم المطالبة
- Patient ID / رقم المريض
- Service Date / تاريخ الخدمة
- Diagnosis Code / كود التشخيص
- Procedure Code / كود الإجراء
- Total Amount / المبلغ الإجمالي

### Audit Template
Your template can have any structure. The system will:
1. Match claims by claim number
2. Add new columns for audit results:
   - Website 1 Status
   - Website 2 Status
   - Website 3 Status
   - Discrepancies
   - Final Audit Status

---

## 🎯 Audit Workflow

```
┌─────────────────────────────────────────────────────────┐
│  STEP 1: Load Excel Files                               │
│  - Hospital Excel (NPHIES extract)                      │
│  - Audit Template                                       │
└─────────────────────────────────────────────────────────┘
                         ↓
┌─────────────────────────────────────────────────────────┐
│  STEP 2: Compare & Reconcile                            │
│  - Match claims by number                               │
│  - Find discrepancies                                   │
│  - Flag mismatches                                      │
└─────────────────────────────────────────────────────────┘
                         ↓
┌─────────────────────────────────────────────────────────┐
│  STEP 3: Audit on 3 Websites                            │
│  - Login to CCHI Portal → Search claim → Verify         │
│  - Login to NPHIES Portal → Search claim → Verify       │
│  - Login to TPA Portal → Search claim → Verify          │
└─────────────────────────────────────────────────────────┘
                         ↓
┌─────────────────────────────────────────────────────────┐
│  STEP 4: Fill Template                                  │
│  - Add website verification status                      │
│  - Add discrepancies                                    │
│  - Add final audit decision                             │
└─────────────────────────────────────────────────────────┘
                         ↓
┌─────────────────────────────────────────────────────────┐
│  STEP 5: Export Reports                                 │
│  - Filled template Excel                                │
│  - Complete audit report Excel                          │
└─────────────────────────────────────────────────────────┘
```

---

## 🐛 Troubleshooting

### "Website selectors not found"
- Update the CSS selectors in `audit_config.py`
- Use Chrome DevTools to find correct selectors
- Check if website structure changed

### "Login failed"
- Verify credentials in `.env` file
- Check if website URL is correct
- Some websites may have CAPTCHA (requires manual intervention)

### "Excel file not found"
- Ensure files are in `input/` folder
- Check file names match config

### "Browser doesn't open"
- Set `"headless": False` in config
- Install Playwright browsers: `playwright install chromium`

---

## 📝 Example Run

```bash
$ python nphies_audit_workflow.py

======================================================================
  CCHI/NPHIES CLAIMS AUDIT WORKFLOW
  3-Website Automation with Excel Reconciliation
======================================================================

[STEP 1/5] Loading Excel files...
Loading hospital Excel: input/hospital_claims.xlsx
  ✓ Loaded 127 claims from hospital Excel
Loading template Excel: input/audit_template.xlsx
  ✓ Loaded 127 rows from template

[STEP 2/5] Comparing hospital data with template...
Comparing hospital data with template...
  ✓ Found 127 claims to audit
  ⚠ Discrepancies found: 12

[STEP 3/5] Auditing claims on 3 websites...
Browser launched

Auditing 50 claims across 3 websites
────────────────────────────────────────────────────────────

[Claim 1/50] CLM-2026-00123
  → Opening CCHI Portal...
    ✓ Logged in
    Searching for claim: CLM-2026-00123
    ✓ Search completed
  → Opening NPHIES Portal...
    ✓ Logged in
    Searching for claim: CLM-2026-00123
    ✓ Search completed
  → Opening TPA Portal...
    ✓ Logged in
    Searching for claim: CLM-2026-00123
    ✓ Search completed

...

[STEP 4/5] Filling template with audit results...
  ✓ Saved filled template to: output/filled_template_20260309_143022.xlsx

[STEP 5/5] Exporting audit report...
  ✓ Saved audit report to: output/audit_report_20260309_143022.xlsx

======================================================================
  AUDIT COMPLETE
======================================================================
  Claims processed: 50
  Discrepancies found: 8
  Filled template: output/filled_template_20260309_143022.xlsx
  Audit report: output/audit_report_20260309_143022.xlsx
======================================================================
```

---

## 🔐 Security Notes

- **Never commit `.env` file** to Git (it's in `.gitignore`)
- Use environment variables for production
- Rotate credentials regularly
- Don't share credentials via email/chat

---

## 📞 Support

For issues or questions:
1. Check the troubleshooting section above
2. Review `audit_config.py` for configuration options
3. Check logs in `output/` folder
