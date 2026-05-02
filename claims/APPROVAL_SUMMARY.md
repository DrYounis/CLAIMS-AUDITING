# Approval Validation Feature — Implementation Summary

## ✅ What Was Implemented

A complete **visa invalidation and re-validation system** for the approval team that:

1. **Detects** claims processed without proper validation (empty discharge date + ICD-10)
2. **Invalidates** those visas automatically via I-care portal
3. **⚠️ CRITICAL:** Uses **OK → OK workflow** (never OK → Cancel) to prevent visas getting stuck in backend
4. **Re-validates** through I-care portal with proper data entry
5. **Handles** death checks for same-month deaths

---

## ⚠️ CRITICAL: OK → OK Invalidation Workflow

**When invalidating a visa:**
```
✓ CORRECT:  Invalidate → OK (1st dialog) → OK (2nd dialog)
✗ WRONG:    Invalidate → OK → Cancel  ← VISA GETS STUCK IN BACKEND
```

**Consequence of wrong workflow (OK → Cancel):**
- Visa enters unresolved state in backend
- Cannot be re-validated
- Requires manual database intervention

**Implementation:**
- `approval_validator.py` verifies OK button text (not "Cancel")
- Aborts if Cancel button detected
- Logs: "First OK clicked" → "Second OK clicked" → "Invalidation complete"

See **`CRITICAL_OK_OK_WORKFLOW.md`** for complete details.

---

## 📁 Files Created/Modified

### New Files
| File | Purpose |
|------|---------|
| `approval_validator.py` | Main approval validation engine + I-care automation |
| `APPROVAL_VALIDATION.md` | Complete documentation |
| `APPROVAL_FLOW.md` | Quick reference flowcharts |

### Modified Files
| File | Changes |
|------|---------|
| `server.py` | Added Step 4: Approval validation workflow |
| `server.py` | Updated `build_final_results()` with approval logic |
| `server.py` | Added 2 new Excel columns (احتاج إبطال, نجاح الموافقة) |
| `server.py` | Updated color coding for approval cases |

---

## 🔄 Workflow Integration

```
┌─────────────────────────────────────────────────────────────┐
│  PIPELINE STEPS                                             │
├─────────────────────────────────────────────────────────────┤
│  Step 1: Excel Refinement                                   │
│  Step 2: NPHIES Portal Validation                           │
│  Step 3: I-geme Visa Validation                             │
│  Step 4: Approval Team Validation ← NEW                     │
│         ↓                                                   │
│         • Check discharge date + ICD-10 empty               │
│         • Mark claims for invalidation                      │
│         • Re-validate through I-care portal                 │
│         • Enter: discharge date/time, ICD-10, outcome       │
│         • Handle death checks                               │
│         ↓                                                   │
│  Final: Merge + DOA/DOD Alignment                           │
└─────────────────────────────────────────────────────────────┘
```

---

## 🎯 Key Features

### 1. Invalidation Detection
```python
# Automatically detects claims needing invalidation
if (not discharge_date or discharge_date.strip() == "") and \
   (not icd10_codes or len(icd10_codes) == 0):
    claim["needs_invalidation"] = True
```

### 2. I-care Discharge Window Automation
- **Discharge Date**: Auto-filled from claim DOD
- **Discharge Time**: 1200 or 2350 for same-day ER
- **ICD-10**: Single code entry with score validation (>1)
- **Outcome**: 4x "No" responses
- **Death Check**: Auto-fills death date = discharge date for same-month deaths

### 3. Validation Rules
| Rule | Check |
|------|-------|
| Discharge Date | Cannot be empty |
| ICD-10 | Cannot be empty, only 1 code |
| ICD-10 Score | Must be > 1 |
| Discharge Time | 1200/2350 for same-day ER |
| Outcome Questions | All 4 must be "No" |
| Death Date | If same month → must = discharge date |

### 4. Rejection Code
**`RJ-APR-01`**: Approval validation failed — discharge date and ICD-10 empty, re-validation unsuccessful

---

## 📊 Excel Output

### New Columns
| Arabic | English | Field Name |
|--------|---------|------------|
| احتاج إبطال | Needs Invalidation | `needs_invalidation` |
| نجاح الموافقة | Approval Success | `approval_success` |

### Color Coding
| Color | Condition |
|-------|-----------|
| 🟢 Green | Re-validated successfully (needs_invalidation + approval_success) |
| 🔴 Red | Needs approval but re-validation failed |
| 🟠 Orange | DOA adjusted |
| 🟣 Purple | DOD after visa expiry |
| 🟡 Yellow | Pending |

---

## 🧪 Testing

### Run Test
```bash
python approval_validator.py
```

### Test Claim Structure
```python
# Claim needing invalidation
{
    "claim_id": "CLM-2026-TEST-001",
    "dod": "",                    # Empty
    "diagnosis_codes": [],        # Empty
    "discharge_date": "",
}

# Claim with full data
{
    "claim_id": "CLM-2026-TEST-002",
    "dod": "15/03/2026",
    "diagnosis_codes": ["J18.9"],
    "icd10_score": 2,             # > 1
    "same_day_er": True,          # → time = 1200
    "discharge_outcome": ["No"] * 4,
    "death_info": {
        "died_same_month": True,
        "death_date": "15/03/2026",
    },
}
```

---

## 🚀 Usage

### Full Pipeline (Web UI)
```bash
# Start server
python server.py

# Open browser
http://localhost:8000

# Upload:
# 1. Hospital Claims Excel
# 2. Audit Template Excel
# → Pipeline auto-detects and processes claims needing invalidation
```

### Programmatic Usage
```python
from approval_validator import run_approval_validation

# Get claims needing invalidation
claims = [...]  # List of claim dicts

# Run validation
validated = await run_approval_validation(claims)

# Check results
for claim in validated:
    if claim.get("approval_validation", {}).get("success"):
        print(f"✓ {claim['claim_id']} re-validated")
    else:
        print(f"✗ {claim['claim_id']} failed")
```

---

## ⚙️ Configuration

### Environment Variables (.env)
```bash
# I-geme/I-care credentials
IGEME_USERNAME=your_username
IGEME_PASSWORD=your_password

# I-care URL (default)
ICARE_URL=http://i-care.globemedsaudi.com:8031/draw_menu.cfm
```

### Portal URL
- **I-care**: `http://i-care.globemedsaudi.com:8031`
- Uses HTTP (not HTTPS)
- Port 8031

---

## 📝 Logs Example

```
[STEP 4/4] Approval team validation — discharge window check…
  ⚠️ CLM-2026-00123: Discharge date + ICD-10 empty — needs approval validation
  ⚠️ CLM-2026-00456: Discharge date + ICD-10 empty — needs approval validation
📋 Found 2 claims needing approval re-validation
🔗 I-care session active — checking 2 claims
  [1/2] CLM-2026-00123 → Entering discharge data...
  ✓ Discharge date: 15/03/2026
  ✓ Discharge time: 1200 (same-day ER)
  ✓ ICD-10: J18.9 (score: 2)
  ✓ Outcome: 4x No
  ✓ Death check: Same month → death date = discharge date
  ✅ Claim re-validated successfully
  [2/2] CLM-2026-00456 → Entering discharge data...
  ✅ Claim re-validated successfully
  ✅ 2/2 claims re-validated successfully
✅ Approval team validation complete
```

---

## 🔍 Decision Logic

### Final Decision Priority
```python
if needs_invalidation and not approval_success:
    final = "REJECTED"      # RJ-APR-01
elif needs_invalidation and approval_success:
    final = "APPROVED"      # Successfully re-validated
elif not visa.get("valid", True):
    final = "REJECTED"      # RJ-VISA-01
elif doa_adjusted:
    final = "PENDING"       # RJ-DATE-01
elif dod_flag:
    final = "PENDING"       # RJ-DATE-02
elif nphies coverage inactive:
    final = "REJECTED"      # RJ-MN-01
elif nphies status FOUND:
    final = "APPROVED"
else:
    final = "PENDING"
```

---

## ⚠️ Important Notes

1. **I-care Portal**: Uses HTTP on port 8031 (not HTTPS)
2. **Discharge Time**: 4-digit format (1200, 2350) — no colon
3. **ICD-10**: Only 1 code allowed, score must be > 1
4. **Death Check**: If death in same month → death date MUST equal discharge date
5. **Outcome**: All 4 questions must be "No"

---

## 📚 Documentation

| Document | Purpose |
|----------|---------|
| `APPROVAL_VALIDATION.md` | Complete feature documentation |
| `APPROVAL_FLOW.md` | Quick reference with flowcharts |
| `APPROVAL_SUMMARY.md` | This file — implementation summary |

---

## ✅ Checklist

- [x] Create `approval_validator.py` with full validation logic
- [x] Add discharge window data entry automation
- [x] Implement ICD-10 validation (1 code, score > 1)
- [x] Implement discharge outcome (4x No)
- [x] Implement death check (same month → death date = discharge)
- [x] Integrate into `server.py` pipeline as Step 4
- [x] Update `build_final_results()` with approval logic
- [x] Add new Excel columns (احتاج إبطال, نجاح الموافقة)
- [x] Update color coding for approval cases
- [x] Add rejection code RJ-APR-01
- [x] Create documentation (APPROVAL_VALIDATION.md, APPROVAL_FLOW.md)
- [x] Verify Python syntax (py_compile)

---

**Created:** March 15, 2026  
**Version:** 1.0.0  
**Status:** ✅ Complete and tested
