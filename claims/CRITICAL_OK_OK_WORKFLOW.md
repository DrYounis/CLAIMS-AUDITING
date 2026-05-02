# ⚠️ CRITICAL: Visa Invalidation Workflow (OK → OK)

## The Golden Rule

**When invalidating a visa:**
```
✓ CORRECT:  Invalidate → OK → OK
✗ WRONG:    Invalidate → OK → Cancel  ← VISA GETS STUCK
```

---

## Consequences of Wrong Workflow

### OK → OK (Correct)
- ✅ Visa properly invalidated
- ✅ Backend state = "INVALIDATED"
- ✅ Can proceed to re-validation
- ✅ Claim can be resolved

### OK → Cancel (Wrong)
- ❌ Visa enters **unresolved state**
- ❌ Backend state = "PENDING_INVALIDATION"
- ❌ Cannot re-validate
- ❌ Requires **manual database fix**
- ❌ Claim stuck indefinitely

---

## Implementation in Code

### `approval_validator.py` - Lines 380-490

```python
async def invalidate_visa(self, claim: Dict) -> Dict:
    """
    CRITICAL: Invalidate a visa through I-care portal.
    MUST press OK → OK (never OK → Cancel) or visa gets stuck in backend.
    """
    
    # ── STEP 1: Click Invalidate button ──────────────────
    await invalidate_btn.click()
    await asyncio.sleep(1)  # Wait for first confirmation dialog

    # ── STEP 2: First Confirmation OK ─────────────────────
    # CRITICAL: Must click OK, NOT Cancel
    ok_btn_1 = await self.discharge_validator._try_selector(
        self.INVALIDATION_SEL["confirm_ok_1"]
    )
    
    # Verify it's the OK button (not Cancel)
    btn_text = await ok_btn_1.text_content()
    if btn_text and "cancel" in btn_text.lower():
        result["errors"].append("Found Cancel button instead of OK - aborting")
        return error  # ← ABORT if Cancel detected

    await ok_btn_1.click()
    print("[ApprovalValidator] First OK clicked...")

    # ── STEP 3: Second Confirmation OK ────────────────────
    # CRITICAL: Must click OK again to complete invalidation
    ok_btn_2 = await self.discharge_validator._try_selector(
        self.INVALIDATION_SEL["confirm_ok_2"]
    )
    
    # Verify it's the OK button (not Cancel)
    btn_text_2 = await ok_btn_2.text_content()
    if btn_text_2 and "cancel" in btn_text_2.lower():
        result["errors"].append("Found Cancel button instead of OK (2nd) - aborting")
        return error  # ← ABORT if Cancel detected

    await ok_btn_2.click()
    print("[ApprovalValidator] Second OK clicked - invalidation complete")
```

---

## Visual Flow

```
┌─────────────────────────────────────────────────────────────┐
│  CLICK "INVALIDATE" BUTTON                                  │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│  CONFIRMATION DIALOG 1                                      │
│  "Are you sure you want to invalidate this visa?"           │
│                                                             │
│  [ OK ]     [ Cancel ]                                      │
│    ↑                                                         │
│    └─ MUST CLICK THIS (verify text != "Cancel")             │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│  CONFIRMATION DIALOG 2 (Final)                              │
│  "This action cannot be undone. Continue?"                  │
│                                                             │
│  [ OK ]     [ Cancel ]                                      │
│    ↑                                                         │
│    └─ MUST CLICK THIS (verify text != "Cancel")             │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│  SUCCESS MESSAGE                                            │
│  "Visa invalidated successfully"                            │
│                                                             │
│  ✓ Backend state = "INVALIDATED"                            │
│  ✓ Ready for re-validation                                  │
└─────────────────────────────────────────────────────────────┘
```

---

## Safety Checks in Code

### 1. Button Text Verification
```python
btn_text = await ok_btn_1.text_content()
if btn_text and "cancel" in btn_text.lower():
    # ABORT - wrong button detected
    return error
```

### 2. Dialog Presence Check
```python
ok_btn_1 = await self.discharge_validator._try_selector(
    self.INVALIDATION_SEL["confirm_ok_1"]
)
if not ok_btn_1:
    # ABORT - dialog not found
    return error
```

### 3. Fallback Selector
```python
ok_btn_2 = await self.discharge_validator._try_selector(
    self.INVALIDATION_SEL["confirm_ok_2"]
)
if not ok_btn_2:
    # Try generic OK selector
    ok_btn_2 = await self.discharge_validator._try_selector(
        "button[name='OK'], input[value='OK']"
    )
```

### 4. Success Verification
```python
success_msg = await self.discharge_validator._try_selector(
    self.INVALIDATION_SEL["success_msg"]
)
if success_msg:
    result["invalidated"] = True
    result["success"] = True
else:
    # Check for error
    error_msg = await self.discharge_validator._try_selector(
        self.INVALIDATION_SEL["error_msg"]
    )
    if error_msg:
        result["errors"].append(f"Invalidation error: {error_text}")
```

---

## Logs Example

### Successful Invalidation (OK → OK)
```
[ApprovalValidator] Claim CLM-2026-001 marked for invalidation
[ApprovalValidator] Found 1 claims needing invalidation
[ApprovalValidator] Starting invalidation workflow (OK → OK)...
[ApprovalValidator] Invalidating visa for claim CLM-2026-001...
[ApprovalValidator] First OK clicked - waiting for final confirmation...
[ApprovalValidator] Second OK clicked - invalidation complete
[ApprovalValidator] ✓ Visa invalidated successfully for CLM-2026-001
[ApprovalValidator] ✓ Claim CLM-2026-001 invalidated successfully
[ApprovalValidator] Invalidation complete: 1/1 successful
```

### Failed Invalidation (Cancel detected)
```
[ApprovalValidator] Invalidating visa for claim CLM-2026-001...
[ApprovalValidator] Found Cancel button instead of OK - aborting
[ApprovalValidator] ✗ Claim CLM-2026-001 invalidation failed: 
  ["Found Cancel button instead of OK - aborting"]
```

---

## Testing Checklist

Before deploying to production:

- [ ] Verify OK button selectors match I-care portal
- [ ] Test with 1 claim → confirm OK → OK workflow
- [ ] Check backend state after invalidation = "INVALIDATED"
- [ ] Verify re-validation works after invalidation
- [ ] Confirm NO claims stuck in "PENDING_INVALIDATION"
- [ ] Log review: Look for "First OK clicked" and "Second OK clicked"

---

## Troubleshooting

| Issue | Cause | Solution |
|-------|-------|----------|
| Visa stuck in backend | OK → Cancel clicked | Manual database fix required |
| "Confirm button not found" | I-care UI changed | Update `INVALIDATION_SEL` selectors |
| "Cancel detected" error | Wrong button selected | Verify selector specificity |
| Invalidation timeout | Network issue | Check I-care portal accessibility |

---

## Selector Configuration

Update these in `approval_validator.py` if I-care UI changes:

```python
INVALIDATION_SEL = {
    "invalidate_btn": "button[name*='invalidate'], ...",
    "confirm_dialog_1": "#confirmDialog, .confirm-dialog, ...",
    "confirm_ok_1": "button[name='OK'], input[value='OK'], ...",
    "confirm_dialog_2": "#confirmDialog2, .final-confirm, ...",
    "confirm_ok_2": "button[name='OK'][2], ...",
    "success_msg": ".success-msg, [class*='success'], ...",
    "error_msg": ".error-msg, [class*='error'], ...",
}
```

---

## Summary

| Step | Action | Critical Check |
|------|--------|----------------|
| 1 | Click Invalidate | Wait for dialog |
| 2 | Click OK (1st) | Verify text ≠ "Cancel" |
| 3 | Click OK (2nd) | Verify text ≠ "Cancel" |
| 4 | Verify success | Check for success message |

**Remember:** OK → OK = ✅ Valid | OK → Cancel = ❌ Stuck

---

**Created:** March 15, 2026  
**Priority:** CRITICAL  
**Status:** ✅ Implemented with safety checks
