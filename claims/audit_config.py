"""
Audit Configuration File
========================
Update this file with your actual:
1. Excel file paths
2. 3 Website URLs and credentials
3. Selectors for each website
"""

import os
from dotenv import load_dotenv

load_dotenv()  # Load environment variables from .env file

# ─────────────────────────────────────────────
#  EXCEL FILES CONFIGURATION
# ─────────────────────────────────────────────

EXCEL_CONFIG = {
    # Hospital Excel (extracted from NPHIES)
    "hospital_excel": "input/hospital_claims.xlsx",
    
    # Your audit template (to fill)
    "audit_template": "input/audit_template.xlsx",
    
    # Output directory for results
    "output_dir": "output",
}


# ─────────────────────────────────────────────
#  3 WEBSITES CONFIGURATION
# ─────────────────────────────────────────────
# IMPORTANT: Update URLs and selectors for your actual websites
# To find selectors: Right-click element → Inspect → Copy CSS selector
# ─────────────────────────────────────────────

WEBSITES = {
    # ── WEBSITE 1: CCHI Portal ──────────────────
    "cchi": {
        "name": "CCHI Portal",
        "description": "مجلس الضمان الصحي التعاوني",
        "url": os.getenv("CCHI_URL", "https://cchi.gov.sa/portal"),
        
        "credentials": {
            "username": os.getenv("CCHI_USERNAME", "your_cchi_username"),
            "password": os.getenv("CCHI_PASSWORD", "your_cchi_password"),
        },
        
        "selectors": {
            # Login page
            "username_field": "#username",
            "password_field": "#password",
            "login_button": "#btn-login",
            
            # After login - claim search
            "search_field": "#claim-search-input",
            "search_button": "#btn-search",
            
            # Results
            "result_table": ".claims-table tbody",
            "claim_number_cell": ".claim-number",
            "patient_cell": ".patient-name",
            "amount_cell": ".claim-amount",
            "status_cell": ".claim-status",
            
            # Navigation
            "logout_button": "#btn-logout",
        },
        
        "enabled": True  # Set False to skip this website
    },
    
    # ── WEBSITE 2: NPHIES Portal ──────────────────
    "nphies": {
        "name": "NPHIES Portal",
        "description": "منصة نافس الوطنية",
        "url": os.getenv("NPHIES_URL", "https://nphies.sa/claims"),
        
        "credentials": {
            "username": os.getenv("NPHIES_USERNAME", "your_nphies_username"),
            "password": os.getenv("NPHIES_PASSWORD", "your_nphies_password"),
        },
        
        "selectors": {
            # Login page
            "username_field": "input[name='username']",
            "password_field": "input[name='password']",
            "login_button": "button[type='submit']",
            
            # After login - claim search
            "search_field": "[data-field='claim-search']",
            "search_button": "[data-action='search']",
            
            # Results
            "result_table": ".nphies-results-table tbody",
            "claim_number_cell": "[data-field='claimId']",
            "patient_cell": "[data-field='patientId']",
            "amount_cell": "[data-field='totalAmount']",
            "status_cell": "[data-field='status']",
            
            # Navigation
            "logout_button": "#logout",
        },
        
        "enabled": True
    },
    
    # ── WEBSITE 3: TPA/Insurance Portal ──────────────────
    "tpa": {
        "name": "TPA Portal",
        "description": "شركة التأمين",
        "url": os.getenv("TPA_URL", "https://tpa-portal.com/claims"),
        
        "credentials": {
            "username": os.getenv("TPA_USERNAME", "your_tpa_username"),
            "password": os.getenv("TPA_PASSWORD", "your_tpa_password"),
        },
        
        "selectors": {
            # Login page
            "username_field": "#user",
            "password_field": "#pass",
            "login_button": "#login-btn",
            
            # After login - claim search
            "search_field": "#search-claim",
            "search_button": "#btn-search",
            
            # Results
            "result_table": ".tpa-table tbody",
            "claim_number_cell": ".claim-id",
            "patient_cell": ".member-id",
            "amount_cell": ".billed-amount",
            "status_cell": ".claim-status",
            
            # Navigation
            "logout_button": "#logout",
        },
        
        "enabled": True
    },
}


# ─────────────────────────────────────────────
#  AUDIT RULES CONFIGURATION
# ─────────────────────────────────────────────

AUDIT_RULES = {
    # Compare these fields between hospital Excel and websites
    "compare_fields": [
        "claim_number",
        "patient_id",
        "service_date",
        "diagnosis_code",
        "procedure_code",
        "total_amount",
    ],
    
    # Tolerance for amount comparison (SAR)
    "amount_tolerance": 0.01,
    
    # Maximum claims to audit per run (0 = unlimited)
    "max_claims": 50,
    
    # Delay between claims (seconds)
    "delay_between_claims": 2,
    
    # Screenshot settings
    "take_screenshots": True,
    "screenshot_dir": "output/screenshots",
}


# ─────────────────────────────────────────────
#  BROWSER CONFIGURATION
# ─────────────────────────────────────────────

BROWSER_CONFIG = {
    # Headless mode (False = visible browser, True = background)
    "headless": False,
    
    # Browser viewport size
    "viewport_width": 1366,
    "viewport_height": 768,
    
    # Slow down actions (for debugging)
    "slow_mo": 100,  # milliseconds
    
    # Timeout for page load (ms)
    "timeout": 30000,
}


# ─────────────────────────────────────────────
#  HELPERS
# ─────────────────────────────────────────────

def get_enabled_websites() -> dict:
    """Get only enabled websites."""
    return {
        key: config for key, config in WEBSITES.items()
        if config.get("enabled", True)
    }


def validate_config() -> bool:
    """Validate configuration before running."""
    import os
    
    errors = []
    
    # Check Excel files
    if not os.path.exists(EXCEL_CONFIG["hospital_excel"]):
        errors.append(f"Hospital Excel not found: {EXCEL_CONFIG['hospital_excel']}")
    
    if not os.path.exists(EXCEL_CONFIG["audit_template"]):
        errors.append(f"Audit template not found: {EXCEL_CONFIG['audit_template']}")
    
    # Check at least one website is enabled
    enabled = get_enabled_websites()
    if not enabled:
        errors.append("No websites enabled. Enable at least one website in config.")
    
    # Check credentials
    for key, config in enabled.items():
        creds = config.get("credentials", {})
        if not creds.get("username") or creds.get("username") == "your_cchi_username":
            errors.append(f"Website '{key}' has default/empty username")
        if not creds.get("password") or creds.get("password") == "your_cchi_password":
            errors.append(f"Website '{key}' has default/empty password")
    
    if errors:
        print("Configuration errors:")
        for err in errors:
            print(f"  ✗ {err}")
        print("\nPlease fix these errors in config.py or .env file")
        return False
    
    print("✓ Configuration validated successfully")
    return True


if __name__ == "__main__":
    validate_config()
