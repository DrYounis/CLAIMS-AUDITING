# Approval Team Visa Validation / Invalidation System

## Overview

This system handles **visa invalidation and re-validation** for claims that were processed without proper approval team validation. It ensures claims have valid discharge data before visa validation.

---

## 🚨 When Invalidation is Required

A claim is **invalidated** when:
- **Discharge Date is EMPTY** AND
- **ICD-10 is EMPTY**

This indicates the claim was processed through the system without proper approval team validation.

---

## ⚠️ CRITICAL: Invalidation Workflow (OK → OK)

**When invalidating a visa, the system MUST:**
1. Click **Invalidate** button
2. Click **OK** (first confirmation dialog)
3. Click **OK** (second confirmation dialog) ← **CRITICAL**
4. **NEVER** click OK → Cancel (visa gets stuck in backend)

**Consequence of OK → Cancel:**
- Visa enters unresolved state in backend
- Cannot be re-validated
- Requires manual intervention to fix

The `approval_validator.py` implements this with explicit checks:
```python
# Verify it's the OK button (not Cancel)
btn_text = await ok_btn_1.text_content()
if btn_text and "cancel" in btn_text.lower():
    # Abort - wrong button
    return error
```

---

## 🔄 Re-validation Workflow

### Step 1: Discharge Window Data Entry

The system enters the following data through **I-care portal** (`i-care.globemedsaudi.com:8031`):

#### A. Discharge Date + Time
- **Discharge Date**: From claim DOD (Date of Discharge)
- **Discharge Time**:
  - `1200` (12:00 PM) for same-day ER services
  - `2350` (11:50 PM) for same-day ER services

#### B. ICD-10 Code Entry
- **Only 1 ICD-10 code** allowed (multiple codes rejected)
- **ICD-10 Score must be > 1**
  - Score ≤ 1 → Rejected (insufficient severity)
  - Score > 1 → Accepted

#### C. Discharge Outcome Questions
Answer **4 questions** with **"No"**:
1. Question 1 → No
2. Question 2 → No
3. Question 3 → No
4. Question 4 → No

#### D. Death Check
If patient **died in the same month** as the claim:
- Tick **"Yes"** for death confirmation
- Enter **Death Date = Discharge Date** (must be same day)
- Death date must match the visa discharge date

---

## 📋 New Rejection Code

| Code | Description |
|------|-------------|
| `RJ-APR-01` | Approval validation failed — discharge date and ICD-10 empty, re-validation unsuccessful |

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────┐
│  CLAIM EVALUATION                                           │
│  Check: Discharge Date + ICD-10 both empty?                 │
└─────────────────────────────────────────────────────────────┘
                            ↓
                  ┌─────────────────┐
                  │   YES → Invalidate Visa  │
                  └─────────────────┘
                            ↓
              ┌─────────────────────────────┐
              │  CRITICAL: OK → OK Workflow │
              │  1. Click Invalidate        │
              │  2. Click OK (1st dialog)   │
              │  3. Click OK (2nd dialog)   │
              │  NEVER: OK → Cancel         │
              └─────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│  RE-VALIDATION THROUGH I-CARE                               │
│  1. Enter Discharge Date + Time (1200/2350)                 │
│  2. Enter ICD-10 (1 code only, score > 1)                   │
│  3. Answer Discharge Outcome (4x No)                        │
│  4. Death Check (if same month → death date = discharge)    │
└─────────────────────────────────────────────────────────────┘
                            ↓
                  ┌─────────────────┐
                  │   Validation Result   │
                  └─────────────────┘
                            ↓
        ┌───────────────────┴───────────────────┐
        │                                       │
    SUCCESS                                 FAILURE
    ✓ Visa re-validated                    ✗ Claim rejected
    ✓ Claim approved                       ✗ Rejection code: RJ-APR-01
```

---

## 📁 New Files

| File | Purpose |
|------|---------|
| `approval_validator.py` | Main approval validation logic + I-care automation |

---

## 🔧 Integration with Pipeline

The approval validation runs as **Step 4** in the server pipeline:

```
Step 1: Excel Refinement
Step 2: NPHIES Portal Validation
Step 3: I-geme Visa Validation
Step 4: Approval Team Validation ← NEW
        ↓
Final: Merge + DOA/DOD Alignment
```

---

## 📊 Excel Output Columns

Two new columns added to output Excel:

| Arabic | English | Description |
|--------|---------|-------------|
| احتاج إبطال | Needs Invalidation | Claim had empty discharge + ICD-10 |
| نجاح الموافقة | Approval Success | Re-validation was successful |

### Color Coding

| Color | Meaning |
|-------|---------|
| 🟢 Green | Re-validated successfully (needs_invalidation + approval_success) |
| 🔴 Red | Needs approval but re-validation failed |
| 🟠 Orange | DOA adjusted |
| 🟣 Purple | DOD after visa expiry |
| 🟡 Yellow | Pending review |

---

## 🧪 Testing

### Test Claim (Needs Invalidation)
```python
{
    "claim_id": "CLM-2026-TEST-001",
    "dod": "",                    # Empty → triggers invalidation
    "diagnosis_codes": [],        # Empty → triggers invalidation
    "discharge_date": "",
}
```

### Test Claim (Valid, No Invalidation)
```python
{
    "claim_id": "CLM-2026-TEST-002",
    "dod": "15/03/2026",
    "diagnosis_codes": ["J18.9"],
    "icd10_score": 2,             # > 1 → valid
    "same_day_er": True,          # → discharge time = 1200
    "discharge_outcome": ["No", "No", "No", "No"],
    "death_info": {
        "died_same_month": True,
        "death_date": "15/03/2026",  # Same as discharge
    },
}
```

---

## 🚀 Usage

### Run Full Pipeline (with approval validation)
```bash
python server.py
# Open http://localhost:8000
# Upload Excel files → Pipeline auto-detects claims needing invalidation
```

### Test Approval Validator Directly
```bash
python approval_validator.py
```

---

## ⚠️ Important Notes

1. **I-care URL**: `http://i-care.globemedsaudi.com:8031/draw_menu.cfm`
   - Uses HTTP (not HTTPS)
   - Port 8031

2. **Discharge Time Rules**:
   - Same-day ER services → `1200` or `2350`
   - Other cases → use actual discharge time

3. **ICD-10 Rules**:
   - Only **1 code** allowed
   - **Score must be > 1**
   - Multiple codes or score ≤ 1 → rejection

4. **Death Check**:
   - If death in same month as claim → death date MUST equal discharge date
   - System auto-fills death date = discharge date

5. **Discharge Outcome**:
   - All 4 questions must be answered "No"
   - Any "Yes" → may trigger additional review

---

## 🔍 Logs & Debugging

Approval validation logs appear in pipeline:

```
[STEP 4/4] Approval team validation — discharge window check…
  ⚠️ CLM-2026-00123: Discharge date + ICD-10 empty — needs approval validation
  📋 Found 3 claims needing approval re-validation
🔗 I-care session active — checking 3 claims
  ✅ 2/3 claims re-validated successfully
✅ Approval team validation complete
```

---

## 📝 Summary

This system ensures **all claims have proper approval team validation** before visa approval by:

1. ✅ Detecting claims with empty discharge date + ICD-10
2. ✅ Invalidating those claims automatically
3. ✅ Re-validating through I-care with proper data entry
4. ✅ Handling death checks for same-month deaths
5. ✅ Color-coding results in output Excel

**Result**: Only properly validated claims receive visa approval.
