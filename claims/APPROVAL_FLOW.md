# Approval Validation Flow — Quick Reference

## Decision Tree

```
CLAIM RECEIVED
    │
    ├─ Check: Discharge Date EMPTY?
    │   └─ AND ICD-10 EMPTY?
    │       │
    │       ├─ NO → Continue normal visa validation
    │       │
    │       └─ YES → MARK FOR INVALIDATION
    │           │
    │           └─ Reason: "Discharge date + ICD-10 empty — approval validation required"
    │
    └─ RE-VALIDATION WORKFLOW (I-care portal)
        │
        ├─ STEP 1: Enter Discharge Date + Time
        │   ├─ Date: From claim DOD
        │   └─ Time: 1200 or 2350 (same-day ER)
        │
        ├─ STEP 2: Enter ICD-10
        │   ├─ Must be ONLY 1 code
        │   └─ Score must be > 1
        │       ├─ Score ≤ 1 → ❌ REJECT
        │       └─ Score > 1 → ✓ Continue
        │
        ├─ STEP 3: Discharge Outcome
        │   └─ Answer 4 questions → All must be "No"
        │
        └─ STEP 4: Death Check
            ├─ Died same month as claim?
            │   ├─ NO → Skip death section
            │   └─ YES →
            │       ├─ Tick "Yes" for death
            │       └─ Enter: Death Date = Discharge Date (must match)
            │
            └─ FINAL RESULT
                │
                ├─ SUCCESS → ✓ Visa re-validated → APPROVED
                │
                └─ FAILURE → ✗ Re-validation failed → REJECTED (RJ-APR-01)
```

---

## Data Entry Screen (I-care)

```
┌─────────────────────────────────────────────────────────┐
│  DISCHARGE WINDOW DATA ENTRY                            │
├─────────────────────────────────────────────────────────┤
│                                                         │
│  Discharge Date: [DD/MM/YYYY] _______________           │
│                                                         │
│  Discharge Time: [▼]                                    │
│                  1200 (12:00 PM)                        │
│                  2350 (11:50 PM)                        │
│                                                         │
│  ICD-10 Code: [____________] (1 code only)              │
│  Score: [___] (must be > 1)                             │
│                                                         │
│  DISCHARGE OUTCOME:                                     │
│  ┌────────────────────────────────────────────────┐    │
│  │ Question 1:  ○ Yes  ● No                       │    │
│  │ Question 2:  ○ Yes  ● No                       │    │
│  │ Question 3:  ○ Yes  ● No                       │    │
│  │ Question 4:  ○ Yes  ● No                       │    │
│  └────────────────────────────────────────────────┘    │
│                                                         │
│  DEATH INFORMATION:                                     │
│  ┌────────────────────────────────────────────────┐    │
│  │ Patient Deceased: ○ Yes ● No                   │    │
│  │                                                 │    │
│  │ If YES:                                         │    │
│  │   Death Date: [DD/MM/YYYY] _______________     │    │
│  │   (Must equal discharge date if same month)    │    │
│  └────────────────────────────────────────────────┘    │
│                                                         │
│              [ Submit ]  [ Cancel ]                     │
└─────────────────────────────────────────────────────────┘
```

---

## Validation Rules Summary

| Field | Rule | Consequence |
|-------|------|-------------|
| **Discharge Date** | Cannot be empty | Invalidation trigger |
| **ICD-10** | Cannot be empty | Invalidation trigger |
| **ICD-10 Count** | Only 1 code allowed | Multiple → reject |
| **ICD-10 Score** | Must be > 1 | Score ≤ 1 → reject |
| **Discharge Time** | 1200 or 2350 for same-day ER | Other cases: actual time |
| **Outcome Q1-4** | All must be "No" | Any "Yes" → review |
| **Death Date** | If same month → must = discharge date | Mismatch → reject |

---

## Excel Output Example

| Claim ID | Provider | DOA | DOD | Needs Invalidation | Approval Success | Final Decision | Rejection Code |
|----------|----------|-----|-----|-------------------|------------------|----------------|----------------|
| CLM-001 | Hospital A | 01/03/26 | 05/03/26 | ✗ | — | APPROVED | — |
| CLM-002 | Hospital B | | | ✓ | ✓ | APPROVED | — |
| CLM-003 | Hospital C | | | ✓ | ✗ | REJECTED | RJ-APR-01 |
| CLM-004 | Hospital D | 10/03/26 | 15/03/26 | ✗ | — | PENDING | RJ-DATE-01 |

**Legend:**
- ✓ = Yes/True
- ✗ = No/False
- — = Not applicable

---

## Color Coding

| Condition | Color | Hex Code |
|-----------|-------|----------|
| Re-validated successfully | 🟢 Green | `#0C3320` |
| Needs approval, failed | 🔴 Red | `#3B0D0D` |
| DOA adjusted | 🟠 Orange | `#3B2000` |
| DOD after visa | 🟣 Purple | `#2D0A3B` |
| Pending | 🟡 Yellow | `#3B2C00` |

---

## API Integration

### Python Import
```python
from approval_validator import ApprovalVisaValidator, run_approval_validation

# Check and re-validate claims
claims_needing_validation = [...]  # List of claim dicts
validated_claims = await run_approval_validation(claims_needing_validation)

# Check results
for claim in validated_claims:
    if claim.get("approval_validation", {}).get("success"):
        print(f"✓ {claim['claim_id']} re-validated")
    else:
        print(f"✗ {claim['claim_id']} failed: {claim.get('approval_flags')}")
```

### Result Structure
```python
{
    "claim_id": "CLM-2026-001",
    "needs_invalidation": True,
    "approval_validation": {
        "success": True,
        "visa_validated": True,
        "discharge_validated": True,
        "errors": [],
        "flags": ["APPROVAL_REVALIDATED"]
    },
    "approval_success": True,
    "final_decision": "APPROVED",
    "rejection_code": "—"
}
```

---

## Troubleshooting

| Issue | Cause | Solution |
|-------|-------|----------|
| I-care login fails | Wrong credentials | Check IGEME_USERNAME/PASSWORD in .env |
| Discharge time not accepting | Wrong format | Use 1200 or 2350 (4 digits, no colon) |
| ICD-10 rejection | Multiple codes or score ≤ 1 | Ensure only 1 code with score > 1 |
| Death date mismatch | Death date ≠ discharge date | Set death date = discharge date |
| Portal timeout | Network issue | Check i-care.globemedsaudi.com:8031 accessible |

---

## Files Modified

| File | Changes |
|------|---------|
| `approval_validator.py` | NEW — Main validation logic |
| `server.py` | Added Step 4: Approval validation |
| `server.py` | Updated `build_final_results()` with approval flags |
| `server.py` | Updated Excel output with 2 new columns |
| `APPROVAL_VALIDATION.md` | NEW — Documentation |

---

**Created:** March 15, 2026  
**Based on:** Approval team workflow requirements  
**Portal:** i-care.globemedsaudi.com:8031
