"""
Portal Configuration — CCHI / TPA Dashboard
============================================
Fill in your portal's URL, credentials, and CSS selectors.

HOW TO FIND SELECTORS:
1. Open your portal in Chrome
2. Right-click on any field → Inspect
3. Copy the CSS selector or use the element's ID/class
   e.g., if field has id="claim-id"  → selector = "#claim-id"
        if field has class="amount"  → selector = ".amount"

RECORDING 10 UPDATE: Reason codes are now dropdown selections, not free text.
"""

# ── CCHI REJECTION CODES (Recording 10) ──
REJECTION_CODES = {
    # Medical Necessity Codes
    "RJ-MN-01": "Services exceed CCHI chapter 4 benefit limits",
    "RJ-MN-02": "Diagnosis does not support inpatient admission",
    "RJ-MN-03": "Procedure/service is cosmetic or not covered",
    "RJ-MN-04": "Lack of clinical deterioration for current level of care",
    "RJ-MN-05": "High-value service requires secondary review",
    
    # ICU/ER Codes
    "RJ-ICU-01": "ICU services without ICU approval",
    "RJ-ICU-02": "ER services claimed but only accommodation approved",
    "RJ-ER-01": "CT/MRI within ER; consultation/injection excluded",
    
    # Medication Codes
    "RJ-MED-01": "High-cost medication (>350 SAR) excluded",
    
    # Package/Price List Codes
    "RJ-PKG-01": "Service not in package; 80% price list rule applies",
    
    # OR Code
    "RJ-OR-01": "Incorrect OR code selection",
    
    # Multiple Procedure Codes
    "RJ-MP-01": "Multiple procedure discount not applied",
    
    # Extension Codes
    "RJ-EXT-01": "Accommodation exceeds 30 days without extension",
}


# ── EXAMPLE: Generic TPA Dashboard Config ──
PORTAL_CONFIG = {
    "portal_url": "https://your-tpa-portal.com/claims",
    "headless": False,  # False = see browser, True = run silently
    "roleplay_mode": True,  # True = dry run, don't click submit

    "credentials": {
        "username": "your_username",
        "password": "your_password",
    },

    # CSS Selectors — map to your portal's HTML elements
    "selectors": {
        # Login page
        "username":         "#username",
        "password":         "#password",
        "login_button":     "#btn-login",

        # Navigation
        "claims_menu":      "#nav-claims",
        "pending_queue":    "#menu-pending-claims",
        "next_claim":       ".claim-row:first-child",  # first pending claim

        # Claim fields (read)
        "claim_id":         "#claim-number",
        "claim_type":       "#claim-type",
        "total_amount":     "#total-billed",
        "pre_auth_number":  "#pre-auth-no",
        "network_status":   "#network-status",
        "diagnosis_codes":  ".icd10-code",        # repeated elements
        "cpt_codes":        ".service-cpt-code",  # repeated elements

        # Decision fields (write)
        "decision_approved":             "#btn-approve",
        "decision_rejected":             "#btn-reject",
        "decision_pending":              "#btn-pend",
        "decision_approved_with_conditions": "#btn-partial",
        
        # Recording 10: Reason code is now a dropdown, not text box
        "reason_dropdown":               "#rejection-code-select",  # Dropdown with rejection codes
        
        "approved_amount":               "#approved-amount",
        "submit_button":                 "#btn-submit-decision",
    },
    
    # Rejection code dropdown options (value must match code exactly)
    "rejection_code_options": list(REJECTION_CODES.keys()),
}


# ── EXAMPLE: NPHIES Portal Config (Saudi National Platform) ──
NPHIES_CONFIG = {
    "portal_url": "https://nphies.sa/portal/claims",
    "headless": False,
    "roleplay_mode": True,  # True = dry run, don't click submit

    "credentials": {
        "username": "your_nphies_user",
        "password": "your_nphies_pass",
    },

    "selectors": {
        # Update these with actual NPHIES portal element IDs
        "username":         "input[name='username']",
        "password":         "input[name='password']",
        "login_button":     "button[type='submit']",
        "claims_menu":      "a[href*='claims']",
        "pending_queue":    "a[href*='pending']",
        "next_claim":       "tr.claim-row:first-child td:first-child a",
        "claim_id":         "[data-field='claimId']",
        "claim_type":       "[data-field='claimType']",
        "total_amount":     "[data-field='totalAmount']",
        "pre_auth_number":  "[data-field='preAuthRef']",
        "network_status":   "[data-field='networkStatus']",
        "diagnosis_codes":  "[data-type='diagnosis'] .code",
        "cpt_codes":        "[data-type='procedure'] .code",
        "decision_approved": "button[data-action='approve']",
        "decision_rejected": "button[data-action='reject']",
        "decision_pending":  "button[data-action='pend']",
        "reason_dropdown":   "select[name='rejectionCode']",  # Replaces comment_box
        "approved_amount":   "input[name='approvedAmount']",
        "submit_button":     "button[data-action='submit']",
    }
}
