# 🎉 CCHI Claims Audit System - Build Complete

## ✅ What Was Built

Based on **Recording 10** training, I've created a complete **3-Website Claims Audit Automation System**:

---

## 📦 New Files Created

| File | Purpose |
|------|---------|
| `nphies_audit_workflow.py` | **Main workflow** - Automates 3 websites + Excel reconciliation |
| `audit_config.py` | **Configuration** - Website URLs, credentials, selectors |
| `excel_processor.py` | **Excel handling** - NPHIES data parsing, template filling |
| `.env.example` | **Credentials template** - Secure credential storage |
| `.gitignore` | **Security** - Protects credentials from Git |
| `SETUP_GUIDE.md` | **Documentation** - Detailed setup instructions |
| `setup.sh` | **Quick setup** - One-command installation |
| `requirements.txt` | **Dependencies** - Python packages needed |

---

## 🔄 Complete Workflow

```
┌──────────────────────────────────────────────────────────────┐
│  INPUT: 2 Excel Files                                        │
│  1. Hospital Excel (from NPHIES)                             │
│  2. Audit Template (your template)                           │
└──────────────────────────────────────────────────────────────┘
                            ↓
┌──────────────────────────────────────────────────────────────┐
│  STEP 1: Load & Compare Excel Files                          │
│  - Extract hospital claims                                   │
│  - Load template                                             │
│  - Find discrepancies                                        │
└──────────────────────────────────────────────────────────────┘
                            ↓
┌──────────────────────────────────────────────────────────────┐
│  STEP 2: Audit on 3 Websites (with login)                    │
│  ✓ CCHI Portal (مجلس الضمان الصحي)                           │
│  ✓ NPHIES Portal (منصة نافس)                                 │
│  ✓ TPA Portal (شركة التأمين)                                 │
└──────────────────────────────────────────────────────────────┘
                            ↓
┌──────────────────────────────────────────────────────────────┐
│  STEP 3: Fill Template with Results                          │
│  - Website 1/2/3 verification status                         │
│  - Discrepancies found                                       │
│  - Final audit decision                                      │
└──────────────────────────────────────────────────────────────┘
                            ↓
┌──────────────────────────────────────────────────────────────┐
│  OUTPUT: 2 Excel Files                                       │
│  1. Filled Template (audit results)                          │
│  2. Complete Audit Report                                    │
└──────────────────────────────────────────────────────────────┘
```

---

## 🚀 How to Use

### Quick Start (5 steps)

```bash
# 1. Install dependencies
pip install -r requirements.txt
playwright install chromium

# 2. Create folders
mkdir -p input output

# 3. Copy credentials template
cp .env.example .env

# 4. Edit .env with your 3 website credentials
#    CCHI_USERNAME=...
#    NPHIES_USERNAME=...
#    TPA_USERNAME=...

# 5. Place Excel files in input/
#    - hospital_claims.xlsx
#    - audit_template.xlsx

# 6. Run audit
python nphies_audit_workflow.py
```

---

## ⚙️ Configuration Required

### 1. Credentials (`.env` file)
```
CCHI_USERNAME=your_username
CCHI_PASSWORD=your_password

NPHIES_USERNAME=your_username
NPHIES_PASSWORD=your_password

TPA_USERNAME=your_username
TPA_PASSWORD=your_password
```

### 2. Website Selectors (`audit_config.py`)

**IMPORTANT:** You must update the CSS selectors to match your actual websites:

```python
WEBSITES = {
    "cchi": {
        "url": "https://cchi.gov.sa/portal",
        "selectors": {
            "username_field": "#username",  # ← Update this
            "password_field": "#password",  # ← Update this
            "login_button": "#btn-login",   # ← Update this
            "search_field": "#search",      # ← Update this
            "result_table": ".results"      # ← Update this
        }
    }
}
```

**How to find selectors:**
1. Open website in Chrome
2. Right-click on field → **Inspect**
3. Look for `id="username"` → use `"#username"`
4. Look for `class="search-box"` → use `".search-box"`

---

## 📊 Recording 10 Rules Implemented

### Audit Rules
- ✅ ICU/ER admission validation
- ✅ 30-day accommodation limits
- ✅ Medication exclusion (>350 SAR)
- ✅ Package vs price list (80% rule)
- ✅ OR code selection (25% rule)
- ✅ Multiple procedure discounts
- ✅ CT/MRI within ER visits

### Rejection Codes
- ✅ RJ-MN-01 through RJ-MN-05 (CCHI standards)
- ✅ RJ-ICU-01, RJ-ICU-02 (ICU/ER rules)
- ✅ RJ-MED-01 (medication exclusion)
- ✅ RJ-PKG-01 (package/price list)
- ✅ RJ-OR-01 (OR code selection)
- ✅ RJ-MP-01 (multiple procedures)
- ✅ RJ-ER-01 (CT/MRI in ER)
- ✅ RJ-EXT-01 (accommodation extension)

---

## 📁 File Structure

```
claims/
├── input/                          # Place your Excel files here
│   ├── hospital_claims.xlsx        # From hospital (NPHIES extract)
│   └── audit_template.xlsx         # Your template to fill
├── output/                         # Results saved here
│   ├── filled_template_*.xlsx      # Filled template with results
│   └── audit_report_*.xlsx         # Complete audit report
├── nphies_audit_workflow.py        # Main 3-website workflow
├── audit_config.py                 # Configuration (UPDATE THIS)
├── excel_processor.py              # Excel utilities
├── auditor_agent.py                # Single claim auditor
├── stealth_brain.py                # AI audit brain
├── run.py                          # Runner script
├── config.py                       # Portal configuration
├── .env                            # Credentials (CREATE THIS)
├── .env.example                    # Template for .env
├── requirements.txt                # Python dependencies
├── SETUP_GUIDE.md                  # Detailed setup guide
├── README.md                       # Main documentation
└── setup.sh                        # Quick setup script
```

---

## 🎯 Key Features

### Excel Processing
- ✅ Arabic/English column detection
- ✅ Date formatting (DD/MM/YYYY)
- ✅ Data validation
- ✅ Discrepancy detection
- ✅ Template auto-filling

### Website Automation
- ✅ Auto-login to 3 websites
- ✅ Claim search automation
- ✅ Data extraction
- ✅ Screenshot support (optional)
- ✅ Session management

### Security
- ✅ Credentials in `.env` (not in Git)
- ✅ Environment variable support
- ✅ Secure credential handling

### Flexibility
- ✅ Enable/disable individual websites
- ✅ Configurable claim limits
- ✅ Adjustable delays
- ✅ Custom selectors per website

---

## 📝 Next Steps

1. **Update credentials** in `.env` file
2. **Place Excel files** in `input/` folder
3. **Update website selectors** in `audit_config.py`
4. **Run setup script**: `./setup.sh`
5. **Test run**: `python nphies_audit_workflow.py`

---

## 📖 Documentation

- **README.md** - Main documentation
- **SETUP_GUIDE.md** - Detailed setup instructions
- **audit_config.py** - Configuration options
- **Recording 10 transcript.txt** - Original training

---

## 🆘 Support

If you encounter issues:

1. Check **SETUP_GUIDE.md** troubleshooting section
2. Verify credentials in `.env`
3. Update website selectors in `audit_config.py`
4. Check logs in `output/` folder

---

## ✅ Summary

You now have a **complete automation system** that:
- ✅ Reads hospital Excel (NPHIES extract)
- ✅ Reads your audit template
- ✅ Logs into **3 websites** automatically
- ✅ Verifies claims on each website
- ✅ Compares and finds discrepancies
- ✅ Fills template with results
- ✅ Exports complete audit reports

**All trained on Recording 10 + customized for your 3-website workflow!**

---

**Built:** March 9, 2026  
**Based on:** Recording 10 Training Session  
**System:** CCHI/NPHIES Claims Audit Automation
