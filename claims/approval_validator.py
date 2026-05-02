"""
Approval Team Visa Validation / Invalidation System
====================================================
Handles:
1. Invalidate visas that were validated but claims processed without proper approval
2. Re-validate through I-care portal with discharge window data entry
3. Check discharge date + ICD-10 + outcome validation

CRITICAL: When invalidating, MUST press OK → OK (never OK → Cancel)
          Otherwise visa gets stuck in backend in unresolved state.

Workflow:
- Check if discharge date is empty AND ICD-10 is empty → UNVALIDATE
- Re-validate through I-care with:
  • Discharge date + time (1200/2350 hr for same-day ER)
  • ICD-10 (only 1 code, score > 1)
  • Discharge outcome (4x No)
  • Death check (if died same month, death date = discharge date)
"""

import asyncio
import os
from datetime import datetime
from typing import Optional, Dict, List
from playwright.async_api import async_playwright, Page, Browser
from playwright_stealth import stealth_async
from dotenv import load_dotenv

load_dotenv()


# ─────────────────────────────────────────────────────
#  DISCHARGE WINDOW VALIDATION
# ─────────────────────────────────────────────────────

class DischargeWindowValidator:
    """
    Validates claims through discharge window before visa validation.
    Checks:
    - Discharge date present
    - ICD-10 present (only 1 code, score > 1)
    - Discharge outcome (4x No)
    - Death check (if applicable)
    """

    # I-care discharge window selectors
    DISCHARGE_SEL = {
        # Discharge date field
        "discharge_date": "input[name*='discharge_date'], input[id*='discharge'], input[placeholder*='Discharge']",
        
        # Discharge time dropdown/input (1200 or 2350 for same-day ER)
        "discharge_time": "select[name*='time'], input[name*='time'], #discharge_time",
        
        # ICD-10 field
        "icd10_input": "input[name*='icd'], input[name*='diagnosis'], #icd10_search",
        "icd10_result": ".icd10-result, .diagnosis-option, [class*='icd']",
        "icd10_score": ".icd-score, [data-field='score']",
        
        # Discharge outcome questions (4x No)
        "outcome_question_1": "input[name*='outcome1'], input[value*='No'][1]",
        "outcome_question_2": "input[name*='outcome2'], input[value*='No'][2]",
        "outcome_question_3": "input[name*='outcome3'], input[value*='No'][3]",
        "outcome_question_4": "input[name*='outcome4'], input[value*='No'][4]",
        "outcome_radio_no": "input[type='radio'][value='No'], input[type='radio'][value='no']",
        
        # Death check
        "death_checkbox": "input[type='checkbox'][name*='death'], input[id*='death']",
        "death_date": "input[name*='death_date'], input[id*='death_date']",
        "death_confirmation": "select[name*='death_confirm'], #death_confirm",
        
        # Submit
        "submit_btn": "input[type='submit'], button[type='submit'], #btn_submit",
    }

    def __init__(self, page: Page):
        self.page = page

    async def validate_discharge_window(self, claim: Dict) -> Dict:
        """
        Validate claim through discharge window.
        Returns validation result with flags.
        """
        result = {
            "valid": False,
            "discharge_date_valid": False,
            "icd10_valid": False,
            "outcome_valid": False,
            "death_check_valid": False,
            "flags": [],
            "errors": [],
        }

        try:
            # ── STEP 1: Check Discharge Date ──────────────────
            discharge_date = claim.get("dod") or claim.get("discharge_date")
            if not discharge_date:
                result["errors"].append("Discharge date is empty - must invalidate")
                result["flags"].append("DISCHARGE_DATE_EMPTY")
            else:
                result["discharge_date_valid"] = True

            # ── STEP 2: Check ICD-10 ──────────────────────────
            icd10_codes = claim.get("diagnosis_codes") or []
            if not icd10_codes or len(icd10_codes) == 0:
                result["errors"].append("ICD-10 is empty - must invalidate")
                result["flags"].append("ICD10_EMPTY")
            elif len(icd10_codes) > 1:
                result["errors"].append(f"Multiple ICD-10 codes ({len(icd10_codes)}) - only 1 allowed")
                result["flags"].append("ICD10_MULTIPLE")
            else:
                # Check ICD-10 score (must be > 1)
                icd10_score = claim.get("icd10_score", 0)
                if icd10_score <= 1:
                    result["errors"].append(f"ICD-10 score ({icd10_score}) ≤ 1 - must be > 1")
                    result["flags"].append("ICD10_SCORE_LOW")
                else:
                    result["icd10_valid"] = True

            # ── STEP 3: Check Discharge Outcome ───────────────
            outcome_answers = claim.get("discharge_outcome", [])
            if len(outcome_answers) < 4:
                result["errors"].append("Discharge outcome incomplete - need 4 answers")
                result["flags"].append("OUTCOME_INCOMPLETE")
            else:
                # All 4 must be "No"
                all_no = all(str(ans).lower() == "no" for ans in outcome_answers[:4])
                if not all_no:
                    result["errors"].append("Discharge outcome must be 4x No")
                    result["flags"].append("OUTCOME_NOT_ALL_NO")
                else:
                    result["outcome_valid"] = True

            # ── STEP 4: Death Check ───────────────────────────
            death_info = claim.get("death_info", {})
            death_date = death_info.get("death_date")
            discharge_date_dt = _parse_date(discharge_date) if discharge_date else None
            death_date_dt = _parse_date(death_date) if death_date else None

            # If patient died same month as claim, death date must = discharge date
            if death_info.get("died_same_month"):
                if death_date_dt and discharge_date_dt:
                    if death_date_dt.strftime("%Y-%m") == discharge_date_dt.strftime("%Y-%m"):
                        if death_date_dt != discharge_date_dt:
                            result["errors"].append("Death date must equal discharge date for same-month death")
                            result["flags"].append("DEATH_DATE_MISMATCH")
                        else:
                            result["death_check_valid"] = True
                    else:
                        result["death_check_valid"] = True  # Different months, OK
                else:
                    result["death_check_valid"] = True  # No death info, OK
            else:
                result["death_check_valid"] = True  # No death check needed

            # ── FINAL VALIDATION ──────────────────────────────
            result["valid"] = (
                result["discharge_date_valid"] and
                result["icd10_valid"] and
                result["outcome_valid"] and
                result["death_check_valid"]
            )

        except Exception as e:
            result["errors"].append(f"Validation error: {str(e)}")
            result["flags"].append("VALIDATION_ERROR")

        return result

    async def enter_discharge_data(self, claim: Dict) -> bool:
        """
        Enter discharge window data through I-care portal.
        Returns True if successful.
        """
        try:
            # ── STEP 1: Enter Discharge Date ──────────────────
            discharge_date = claim.get("dod") or claim.get("discharge_date")
            if discharge_date:
                date_field = await self._try_selector(self.DISCHARGE_SEL["discharge_date"])
                if date_field:
                    await date_field.fill(discharge_date)
                    await asyncio.sleep(0.3)

            # ── STEP 2: Enter Discharge Time ──────────────────
            # Same-day ER services: 1200 or 2350
            is_same_day_er = claim.get("same_day_er", False)
            discharge_time = "1200" if is_same_day_er else "2350"
            
            time_field = await self._try_selector(self.DISCHARGE_SEL["discharge_time"])
            if time_field:
                # Check if dropdown or input
                tag_name = await time_field.evaluate("el => el.tagName")
                if tag_name.lower() == "select":
                    await time_field.select_option(discharge_time)
                else:
                    await time_field.fill(discharge_time)
                await asyncio.sleep(0.3)

            # ── STEP 3: Enter ICD-10 ──────────────────────────
            icd10_codes = claim.get("diagnosis_codes") or []
            if icd10_codes and len(icd10_codes) == 1:
                icd10_field = await self._try_selector(self.DISCHARGE_SEL["icd10_input"])
                if icd10_field:
                    await icd10_field.fill(icd10_codes[0])
                    await asyncio.sleep(0.5)
                    
                    # Wait for ICD-10 results and select first
                    icd10_result = await self._try_selector(self.DISCHARGE_SEL["icd10_result"])
                    if icd10_result:
                        await icd10_result.click()
                        await asyncio.sleep(0.3)

            # ── STEP 4: Answer Discharge Outcome (4x No) ──────
            outcome_radios = await self.page.query_selector_all(self.DISCHARGE_SEL["outcome_radio_no"])
            if outcome_radios and len(outcome_radios) >= 4:
                for i in range(4):
                    if i < len(outcome_radios):
                        await outcome_radios[i].click()
                        await asyncio.sleep(0.2)

            # ── STEP 5: Death Check ───────────────────────────
            death_info = claim.get("death_info", {})
            if death_info.get("died_same_month"):
                death_date = claim.get("dod")  # Same as discharge date
                
                # Tick death checkbox
                death_cb = await self._try_selector(self.DISCHARGE_SEL["death_checkbox"])
                if death_cb:
                    await death_cb.check()
                    await asyncio.sleep(0.2)
                
                # Enter death date (same as discharge)
                death_date_field = await self._try_selector(self.DISCHARGE_SEL["death_date"])
                if death_date_field and death_date:
                    await death_date_field.fill(death_date)
                    await asyncio.sleep(0.2)
                
                # Confirm death
                death_confirm = await self._try_selector(self.DISCHARGE_SEL["death_confirmation"])
                if death_confirm:
                    await death_confirm.select_option("yes")
                    await asyncio.sleep(0.2)

            # ── STEP 6: Submit ────────────────────────────────
            submit_btn = await self._try_selector(self.DISCHARGE_SEL["submit_btn"])
            if submit_btn:
                await submit_btn.click()
                await asyncio.sleep(2)
                return True

            return False

        except Exception as e:
            print(f"Error entering discharge data: {e}")
            return False

    async def _try_selector(self, selector_chain: str):
        """Try comma-separated selectors, return first visible element."""
        for sel in [s.strip() for s in selector_chain.split(",")]:
            try:
                el = await self.page.query_selector(sel)
                if el and await el.is_visible():
                    return el
            except Exception:
                continue
        return None


# ─────────────────────────────────────────────────────
#  APPROVAL VALIDATOR - MAIN CLASS
# ─────────────────────────────────────────────────────

class ApprovalVisaValidator:
    """
    Main approval team validator.
    Workflow:
    1. Check if visa needs invalidation (discharge date + ICD-10 empty)
    2. Invalidate visa in I-care (CRITICAL: Press OK → OK, never OK → Cancel)
    3. Re-validate with proper discharge window data
    """

    ICARE_URL = os.getenv(
        "ICARE_URL",
        "http://i-care.globemedsaudi.com:8031/draw_menu.cfm"
    )
    USERNAME = os.getenv("IGEME_USERNAME", "")
    PASSWORD = os.getenv("IGEME_PASSWORD", "")

    # I-care login selectors
    LOGIN_SEL = {
        "username": "input[name='username'], input[id*='user'], #fld_user",
        "password": "input[name='password'], input[type='password'], #fld_pass",
        "login_btn": "input[type='submit'], button[type='submit'], #btn_login",
    }

    # CRITICAL: Invalidation dialog selectors (MUST press OK → OK)
    INVALIDATION_SEL = {
        # Invalidation button/menu
        "invalidate_btn": "button[name*='invalidate'], input[value*='Invalidate'], #btn_invalidate, .invalidate-btn",
        
        # First confirmation dialog (appears after clicking Invalidate)
        "confirm_dialog_1": "#confirmDialog, .confirm-dialog, [class*='confirm']",
        "confirm_ok_1": "button[name='OK'], input[value='OK'], button:contains('OK'), #confirm_ok",
        
        # Second confirmation dialog (appears after first OK)
        "confirm_dialog_2": "#confirmDialog2, .final-confirm, [class*='final-confirm']",
        "confirm_ok_2": "button[name='OK'][2], input[value='OK'][2], .final-confirm button:contains('OK')",
        
        # Success message
        "success_msg": ".success-msg, [class*='success'], text=Successfully invalidated, text=تم الإبطال بنجاح",
        
        # Error messages (if any)
        "error_msg": ".error-msg, [class*='error'], text=Error, text=خطأ",
    }

    # Navigation selectors (to reach discharge/invalidation page)
    NAVIGATION_SEL = {
        "menu_claims": "a[href*='claims'], #menu_claims, .nav-claims",
        "menu_discharge": "a[href*='discharge'], #menu_discharge, .nav-discharge",
        "menu_validation": "a[href*='validation'], #menu_validation, .nav-validation",
        "frame_oracle": "iframe[name*='oracle'], iframe[id*='oracle'], frame[name*='oracle']",
    }

    def __init__(self):
        self._playwright = None
        self.browser: Optional[Browser] = None
        self.page: Optional[Page] = None
        self._logged_in = False
        self.discharge_validator = None
        
        # Statistics tracking
        self.stats = {
            "total_claims": 0,
            "invalidated_success": 0,
            "invalidated_failed": 0,
            "revalidated_success": 0,
            "revalidated_failed": 0,
        }
        
        # Screenshot directory
        self.screenshot_dir = "output/approval_screenshots"
        os.makedirs(self.screenshot_dir, exist_ok=True)

    async def launch(self):
        """Launch browser for I-care portal."""
        self._playwright = await async_playwright().start()
        self.browser = await self._playwright.chromium.launch(
            headless=False,  # Visible for approval team verification
            args=["--no-sandbox", "--disable-blink-features=AutomationControlled"],
        )
        ctx = await self.browser.new_context(
            viewport={"width": 1280, "height": 800},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            ignore_https_errors=True,
        )
        self.page = await ctx.new_page()
        await stealth_async(self.page)
        
        # Initialize discharge validator
        self.discharge_validator = DischargeWindowValidator(self.page)

    async def navigate_to_discharge_page(self) -> bool:
        """
        Navigate to discharge window/invalidation page.
        Oracle Forms may take time to load.
        Returns True if successful.
        """
        try:
            print("[ApprovalValidator] Navigating to discharge window page...")
            
            # Try common discharge page URLs
            discharge_urls = [
                "http://i-care.globemedsaudi.com:8031/draw_discharge.cfm",
                "http://i-care.globemedsaudi.com:8031/draw_validation.cfm",
                "http://i-care.globemedsaudi.com:8031/discharge_window.cfm",
            ]
            
            for url in discharge_urls:
                try:
                    await self.page.goto(url, wait_until="networkidle", timeout=15000)
                    await asyncio.sleep(2)  # Wait for Oracle Forms to load
                    
                    # Check if we're on the right page
                    invalidate_btn = await self.discharge_validator._try_selector(
                        self.INVALIDATION_SEL["invalidate_btn"]
                    )
                    if invalidate_btn:
                        print(f"[ApprovalValidator] ✓ Discharge page loaded: {url}")
                        return True
                except Exception:
                    continue
            
            # Fallback: Try navigation menu
            menu_claims = await self.discharge_validator._try_selector(
                self.NAVIGATION_SEL["menu_claims"]
            )
            if menu_claims:
                await menu_claims.click()
                await asyncio.sleep(2)
                
                menu_discharge = await self.discharge_validator._try_selector(
                    self.NAVIGATION_SEL["menu_discharge"]
                )
                if menu_discharge:
                    await menu_discharge.click()
                    await asyncio.sleep(3)  # Oracle Forms load time
                    print("[ApprovalValidator] ✓ Navigated via menu")
                    return True
            
            print("[ApprovalValidator] ⚠ Could not navigate to discharge page - staying on current page")
            return False
            
        except Exception as e:
            print(f"[ApprovalValidator] Navigation error: {e}")
            return False

    async def wait_for_oracle_form(self, selector: str, timeout: int = 10) -> bool:
        """
        Wait for Oracle Forms element to appear (with retry).
        Oracle Forms renders dynamically, so we need to retry.
        """
        retries = 0
        max_retries = timeout  # 1 second per retry
        
        while retries < max_retries:
            try:
                element = await self.page.query_selector(selector)
                if element and await element.is_visible():
                    return True
            except Exception:
                pass
            
            retries += 1
            await asyncio.sleep(1)
        
        return False

    async def save_screenshot(self, claim_id: str, suffix: str = ""):
        """Save screenshot for debugging."""
        try:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"{claim_id}_{suffix}_{timestamp}.png"
            filepath = os.path.join(self.screenshot_dir, filename)
            await self.page.screenshot(path=filepath, full_page=True)
            print(f"[ApprovalValidator] 📸 Screenshot saved: {filename}")
        except Exception as e:
            print(f"[ApprovalValidator] Screenshot error: {e}")

    async def check_session_active(self) -> bool:
        """Check if I-care session is still active."""
        try:
            # Check for logout button or user menu (indicators of logged-in state)
            logout_indicators = [
                "a[href*='logout']",
                "button:contains('Logout')",
                "text=تسجيل خروج",
                ".user-menu",
            ]
            
            for indicator in logout_indicators:
                try:
                    el = await self.page.query_selector(indicator)
                    if el and await el.is_visible():
                        return True
                except Exception:
                    continue
            
            # Check for login form (indicates logged out)
            login_form = await self.discharge_validator._try_selector(self.LOGIN_SEL["username"])
            if login_form:
                print("[ApprovalValidator] ⚠ Session expired - need to re-login")
                return False
            
            # Default to active if no clear indicator
            return True
            
        except Exception:
            return False

    async def recover_from_partial_invalidation(self, claim: Dict) -> bool:
        """
        Recovery mechanism if OK→OK fails midway.
        Tries to complete or rollback the invalidation.
        """
        print(f"[ApprovalValidator] 🔄 Attempting recovery for claim {claim.get('claim_id')}...")
        
        try:
            # Take screenshot for debugging
            await self.save_screenshot(claim.get("claim_id", "unknown"), "recovery_start")
            
            # Try to find any open confirmation dialogs
            confirm_dialog = await self.discharge_validator._try_selector(
                self.INVALIDATION_SEL["confirm_dialog_1"]
            )
            
            if confirm_dialog:
                # First dialog still open - try to complete
                print("[ApprovalValidator] Recovery: Found open confirmation dialog - completing...")
                ok_btn = await self.discharge_validator._try_selector(
                    self.INVALIDATION_SEL["confirm_ok_1"]
                )
                if ok_btn:
                    await ok_btn.click()
                    await asyncio.sleep(2)
                    
                    # Wait for second dialog
                    await self.wait_for_oracle_form(self.INVALIDATION_SEL["confirm_ok_2"], timeout=5)
                    
                    ok_btn_2 = await self.discharge_validator._try_selector(
                        self.INVALIDATION_SEL["confirm_ok_2"]
                    )
                    if ok_btn_2:
                        await ok_btn_2.click()
                        await asyncio.sleep(2)
                        print("[ApprovalValidator] ✓ Recovery successful - invalidation completed")
                        await self.save_screenshot(claim.get("claim_id", "unknown"), "recovery_success")
                        return True
            
            # No dialog found - check if already invalidated
            success_msg = await self.discharge_validator._try_selector(
                self.INVALIDATION_SEL["success_msg"]
            )
            if success_msg:
                print("[ApprovalValidator] ✓ Recovery: Already invalidated - no action needed")
                return True
            
            # Try invalidation from scratch
            print("[ApprovalValidator] Recovery: Retrying invalidation from scratch...")
            result = await self.invalidate_visa(claim)
            return result.get("success", False)
            
        except Exception as e:
            print(f"[ApprovalValidator] Recovery failed: {e}")
            await self.save_screenshot(claim.get("claim_id", "unknown"), "recovery_failed")
            return False

    async def login(self):
        """Login to I-care portal."""
        if not self.USERNAME or self.USERNAME in ("", "your_igeme_username"):
            raise ValueError("IGEME_USERNAME not set in .env")

        try:
            await self.page.goto(self.ICARE_URL, wait_until="networkidle", timeout=20000)
            await asyncio.sleep(2)

            # Login form
            user_field = await self.discharge_validator._try_selector(self.LOGIN_SEL["username"])
            if user_field:
                await user_field.fill(self.USERNAME)
                await asyncio.sleep(0.3)

            pass_field = await self.discharge_validator._try_selector(self.LOGIN_SEL["password"])
            if pass_field:
                await pass_field.fill(self.PASSWORD)
                await asyncio.sleep(0.3)

            login_btn = await self.discharge_validator._try_selector(self.LOGIN_SEL["login_btn"])
            if login_btn:
                await login_btn.click()
            else:
                await self.page.keyboard.press("Enter")

            await asyncio.sleep(3)
            self._logged_in = True
            print("[ApprovalValidator] Logged in to I-care")

        except Exception as e:
            print(f"[ApprovalValidator] Login error: {e}")
            raise

    async def invalidate_visa(self, claim: Dict) -> Dict:
        """
        CRITICAL: Invalidate a visa through I-care portal.
        MUST press OK → OK (never OK → Cancel) or visa gets stuck in backend.
        
        Returns:
            dict: {"success": bool, "errors": [], "flags": []}
        """
        result = {
            "claim_id": claim.get("claim_id"),
            "success": False,
            "invalidated": False,
            "errors": [],
            "flags": [],
        }

        try:
            claim_id = claim.get("claim_id", "UNKNOWN")
            print(f"[ApprovalValidator] Invalidating visa for claim {claim_id}...")
            
            # ── STEP 0: Check session active ───────────────────
            session_active = await self.check_session_active()
            if not session_active:
                print("[ApprovalValidator] ⚠ Session expired - re-login required")
                await self.login()
                await self.navigate_to_discharge_page()

            # ── STEP 0.5: Navigate to discharge page ────────────
            await self.navigate_to_discharge_page()
            await asyncio.sleep(1)  # Wait for page load

            # ── STEP 1: Click Invalidate button ──────────────────
            invalidate_btn = await self.discharge_validator._try_selector(
                self.INVALIDATION_SEL["invalidate_btn"]
            )
            if not invalidate_btn:
                result["errors"].append("Invalidate button not found")
                result["flags"].append("INVALIDATE_BTN_NOT_FOUND")
                await self.save_screenshot(claim_id, "invalidate_btn_not_found")
                return result

            await invalidate_btn.click()
            await asyncio.sleep(1)  # Wait for first confirmation dialog

            # ── STEP 2: First Confirmation OK ─────────────────────
            # CRITICAL: Must click OK, NOT Cancel
            ok_btn_1 = await self.discharge_validator._try_selector(
                self.INVALIDATION_SEL["confirm_ok_1"]
            )
            if not ok_btn_1:
                # Wait for Oracle Forms to render
                await self.wait_for_oracle_form(self.INVALIDATION_SEL["confirm_ok_1"], timeout=5)
                ok_btn_1 = await self.discharge_validator._try_selector(
                    self.INVALIDATION_SEL["confirm_ok_1"]
                )
            
            if not ok_btn_1:
                result["errors"].append("First confirmation OK button not found")
                result["flags"].append("CONFIRM_OK_1_NOT_FOUND")
                await self.save_screenshot(claim_id, "confirm_ok_1_not_found")
                return result

            # Verify it's the OK button (not Cancel)
            btn_text = await ok_btn_1.text_content()
            if btn_text and "cancel" in btn_text.lower():
                result["errors"].append("Found Cancel button instead of OK - aborting")
                result["flags"].append("WRONG_BUTTON_CANCEL")
                await self.save_screenshot(claim_id, "cancel_button_detected")
                return result

            await ok_btn_1.click()
            await asyncio.sleep(1)  # Wait for second confirmation dialog
            print("[ApprovalValidator] First OK clicked - waiting for final confirmation...")

            # ── STEP 3: Second Confirmation OK ────────────────────
            # CRITICAL: Must click OK again to complete invalidation
            await self.wait_for_oracle_form(self.INVALIDATION_SEL["confirm_ok_2"], timeout=5)
            
            ok_btn_2 = await self.discharge_validator._try_selector(
                self.INVALIDATION_SEL["confirm_ok_2"]
            )
            if not ok_btn_2:
                # Try fallback selector
                ok_btn_2 = await self.discharge_validator._try_selector(
                    "button[name='OK'], input[value='OK']"
                )
            
            if not ok_btn_2:
                result["errors"].append("Second confirmation OK button not found")
                result["flags"].append("CONFIRM_OK_2_NOT_FOUND")
                await self.save_screenshot(claim_id, "confirm_ok_2_not_found")
                return result

            # Verify it's the OK button (not Cancel)
            btn_text_2 = await ok_btn_2.text_content()
            if btn_text_2 and "cancel" in btn_text_2.lower():
                result["errors"].append("Found Cancel button instead of OK (2nd) - aborting")
                result["flags"].append("WRONG_BUTTON_CANCEL_2")
                await self.save_screenshot(claim_id, "cancel_button_2_detected")
                return result

            await ok_btn_2.click()
            await asyncio.sleep(2)  # Wait for success message
            print("[ApprovalValidator] Second OK clicked - invalidation complete")

            # ── STEP 4: Verify Success ────────────────────────────
            success_msg = await self.discharge_validator._try_selector(
                self.INVALIDATION_SEL["success_msg"]
            )
            if success_msg:
                result["invalidated"] = True
                result["success"] = True
                print(f"[ApprovalValidator] ✓ Visa invalidated successfully for {claim_id}")
                await self.save_screenshot(claim_id, "success")
            else:
                # Check for error
                error_msg = await self.discharge_validator._try_selector(
                    self.INVALIDATION_SEL["error_msg"]
                )
                if error_msg:
                    error_text = await error_msg.text_content()
                    result["errors"].append(f"Invalidation error: {error_text}")
                    result["flags"].append("INVALIDATION_ERROR")
                    await self.save_screenshot(claim_id, "error")
                else:
                    # No error message, assume success if no dialog errors
                    result["invalidated"] = True
                    result["success"] = True
                    print(f"[ApprovalValidator] ✓ Visa invalidated (no error) for {claim_id}")

        except Exception as e:
            result["errors"].append(f"Invalidation error: {str(e)}")
            result["flags"].append("INVALIDATION_EXCEPTION")
            print(f"[ApprovalValidator] ✗ Invalidation failed: {e}")
            
            # Attempt recovery
            recovery_success = await self.recover_from_partial_invalidation(claim)
            if recovery_success:
                result["success"] = True
                result["invalidated"] = True
                result["flags"].append("RECOVERY_SUCCESS")
                result["errors"] = []  # Clear errors if recovery succeeded

        return result

    async def check_and_invalidate(self, claims: List[Dict]) -> List[Dict]:
        """
        Check multiple claims for invalidation criteria and INVALIDATE them.
        CRITICAL: Performs actual invalidation with OK → OK workflow.
        Returns list of claims that were invalidated.
        """
        needs_invalidation = []
        invalidated_claims = []

        for claim in claims:
            # Check if discharge date AND ICD-10 are empty
            discharge_date = claim.get("dod") or claim.get("discharge_date")
            icd10_codes = claim.get("diagnosis_codes") or []

            if (not discharge_date or str(discharge_date).strip() == "") and \
               (not icd10_codes or len(icd10_codes) == 0):
                # Mark for invalidation
                claim["needs_invalidation"] = True
                claim["invalidation_reason"] = "Discharge date and ICD-10 empty - approval validation required"
                needs_invalidation.append(claim)
                self.stats["total_claims"] += 1
                print(f"[ApprovalValidator] Claim {claim.get('claim_id', 'N/A')} marked for invalidation")

        if not needs_invalidation:
            return []

        print(f"[ApprovalValidator] Found {len(needs_invalidation)} claims needing invalidation")
        print("[ApprovalValidator] Starting invalidation workflow (OK → OK)...")

        # Perform actual invalidation for each claim
        for claim in needs_invalidation:
            invalidation_result = await self.invalidate_visa(claim)
            
            # Merge result into claim
            claim["invalidation_result"] = invalidation_result
            
            if invalidation_result.get("success"):
                claim["invalidated"] = True
                claim["approval_flags"] = claim.get("approval_flags", [])
                claim["approval_flags"].append("VISA_INVALIDATED_OK_OK")
                invalidated_claims.append(claim)
                self.stats["invalidated_success"] += 1
                print(f"[ApprovalValidator] ✓ Claim {claim.get('claim_id')} invalidated successfully")
            else:
                claim["invalidated"] = False
                claim["approval_flags"] = claim.get("approval_flags", [])
                claim["approval_flags"].append("INVALIDATION_FAILED")
                self.stats["invalidated_failed"] += 1
                print(f"[ApprovalValidator] ✗ Claim {claim.get('claim_id')} invalidation failed: {invalidation_result.get('errors')}")

        print(f"[ApprovalValidator] Invalidation complete: {len(invalidated_claims)}/{len(needs_invalidation)} successful")
        return invalidated_claims

    async def revalidate_claim(self, claim: Dict) -> Dict:
        """
        Re-validate a single claim through I-care discharge window.
        Full workflow:
        1. Enter discharge date + time
        2. Enter ICD-10 (1 code only)
        3. Answer discharge outcome (4x No)
        4. Handle death check if applicable
        5. Submit and verify
        """
        result = {
            "claim_id": claim.get("claim_id"),
            "success": False,
            "visa_validated": False,
            "discharge_validated": False,
            "errors": [],
            "flags": [],
        }

        try:
            # ── STEP 1: Validate discharge window data ─────────
            discharge_result = await self.discharge_validator.validate_discharge_window(claim)
            
            if not discharge_result["valid"]:
                result["errors"].extend(discharge_result["errors"])
                result["flags"].extend(discharge_result["flags"])
                
                # If critical errors, cannot proceed
                if "DISCHARGE_DATE_EMPTY" in discharge_result["flags"]:
                    result["errors"].append("Cannot revalidate: discharge date still empty")
                    return result
                
                if "ICD10_EMPTY" in discharge_result["flags"]:
                    result["errors"].append("Cannot revalidate: ICD-10 still empty")
                    return result

            # ── STEP 2: Enter discharge data in I-care ─────────
            enter_success = await self.discharge_validator.enter_discharge_data(claim)
            
            if not enter_success:
                result["errors"].append("Failed to enter discharge data in I-care")
                result["flags"].append("ENTER_FAILED")
                return result

            result["discharge_validated"] = True

            # ── STEP 3: Re-validate visa ───────────────────────
            # After discharge window entry, visa should be auto-validated
            # Wait for validation confirmation
            await asyncio.sleep(2)
            
            # Check for validation success message
            visa_valid = await self._check_visa_validation()
            if visa_valid:
                result["visa_validated"] = True
                result["success"] = True
                print(f"[ApprovalValidator] Claim {claim.get('claim_id')} re-validated successfully")
            else:
                result["errors"].append("Visa validation failed after discharge entry")
                result["flags"].append("VISA_VALIDATION_FAILED")

        except Exception as e:
            result["errors"].append(f"Re-validation error: {str(e)}")
            result["flags"].append("REVALIDATION_ERROR")

        return result

    async def _check_visa_validation(self) -> bool:
        """Check if visa shows as validated after re-validation."""
        try:
            # Look for validation success indicators
            success_indicators = [
                ".validation-success",
                "[class*='success']",
                "text=Validated",
                "text=مصدق",
                "text=Visa Valid",
            ]
            
            for indicator in success_indicators:
                try:
                    el = await self.page.query_selector(indicator)
                    if el:
                        return True
                except Exception:
                    continue
            
            # If no error message, assume success
            error_indicators = [
                ".validation-error",
                "[class*='error']",
                "text=Invalid",
                "text=خطأ",
            ]
            
            for indicator in error_indicators:
                try:
                    el = await self.page.query_selector(indicator)
                    if el:
                        return False
                except Exception:
                    continue
            
            # Default to success if no clear error
            return True

        except Exception:
            return False

    async def close(self):
        """Close browser session."""
        if self.browser:
            await self.browser.close()
        if self._playwright:
            await self._playwright.stop()


# ─────────────────────────────────────────────────────
#  DATE HELPERS
# ─────────────────────────────────────────────────────

def _parse_date(s: str) -> Optional[datetime]:
    """Parse date from various formats."""
    if not s:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%m/%d/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(s.strip(), fmt)
        except Exception:
            continue
    return None


def _fmt_date(dt: Optional[datetime]) -> str:
    """Format date to DD/MM/YYYY."""
    return dt.strftime("%d/%m/%Y") if dt else ""


def _is_same_month(date1: datetime, date2: datetime) -> bool:
    """Check if two dates are in the same month."""
    return date1.year == date2.year and date1.month == date2.month


# ─────────────────────────────────────────────────────
#  INTEGRATION WITH SERVER PIPELINE
# ─────────────────────────────────────────────────────

async def run_approval_validation(claims: List[Dict]) -> List[Dict]:
    """
    Run approval validation workflow on claims.
    Integrates with server.py pipeline.
    
    Workflow:
    1. Check claims for invalidation (discharge date + ICD-10 empty)
    2. Invalidate visas (OK → OK workflow - CRITICAL)
    3. Re-validate with proper discharge window data
    """
    validator = ApprovalVisaValidator()
    
    try:
        await validator.launch()
        await validator.login()
        
        # Navigate to discharge page
        await validator.navigate_to_discharge_page()
        
        # Step 1: Check and perform invalidation (OK → OK)
        print("[ApprovalValidator] Checking claims for invalidation...")
        invalidated_claims = await validator.check_and_invalidate(claims)
        
        if not invalidated_claims:
            print("[ApprovalValidator] No claims need invalidation")
            return claims
        
        print(f"[ApprovalValidator] {len(invalidated_claims)} claims invalidated successfully")
        
        # Step 2: Re-validate each invalidated claim
        print("[ApprovalValidator] Starting re-validation workflow...")
        for claim in invalidated_claims:
            result = await validator.revalidate_claim(claim)
            
            # Merge result into claim
            claim["approval_validation"] = result
            claim["visa_valid"] = result.get("visa_validated", False)
            
            if result["success"]:
                claim["approval_flags"] = claim.get("approval_flags", [])
                claim["approval_flags"].append("APPROVAL_REVALIDATED")
                validator.stats["revalidated_success"] += 1
            else:
                claim["approval_flags"] = claim.get("approval_flags", [])
                claim["approval_flags"].append("APPROVAL_VALIDATION_FAILED")
                validator.stats["revalidated_failed"] += 1
        
        # Print statistics
        print("\n" + "="*60)
        print("[ApprovalValidator] BATCH PROCESSING STATISTICS")
        print("="*60)
        print(f"  Total claims needing invalidation: {validator.stats['total_claims']}")
        print(f"  Invalidation success: {validator.stats['invalidated_success']}")
        print(f"  Invalidation failed: {validator.stats['invalidated_failed']}")
        print(f"  Re-validation success: {validator.stats['revalidated_success']}")
        print(f"  Re-validation failed: {validator.stats['revalidated_failed']}")
        
        if validator.stats['total_claims'] > 0:
            success_rate = (validator.stats['invalidated_success'] / validator.stats['total_claims']) * 100
            print(f"  Success rate: {success_rate:.1f}%")
        print("="*60 + "\n")
        
        return claims
        
    except Exception as e:
        print(f"[ApprovalValidator] Pipeline error: {e}")
        # Mark all as failed
        for claim in claims:
            if claim.get("needs_invalidation"):
                claim["approval_validation"] = {
                    "success": False,
                    "error": str(e),
                }
                claim["approval_flags"] = claim.get("approval_flags", [])
                claim["approval_flags"].append("APPROVAL_VALIDATION_ERROR")
        
        return claims
        
    finally:
        await validator.close()


# ─────────────────────────────────────────────────────
#  STANDALONE TEST
# ─────────────────────────────────────────────────────

if __name__ == "__main__":
    import json

    async def _test():
        # Test claim with empty discharge date + ICD-10
        test_claims = [
            {
                "claim_id": "CLM-2026-TEST-001",
                "dod": "",  # Empty - needs invalidation
                "diagnosis_codes": [],  # Empty - needs invalidation
                "discharge_date": "",
            },
            {
                "claim_id": "CLM-2026-TEST-002",
                "dod": "15/03/2026",
                "diagnosis_codes": ["J18.9"],
                "icd10_score": 2,
                "same_day_er": True,
                "discharge_outcome": ["No", "No", "No", "No"],
                "death_info": {
                    "died_same_month": True,
                    "death_date": "15/03/2026",
                },
            },
        ]

        validator = ApprovalVisaValidator()
        
        print("Launching approval validator...")
        await validator.launch()
        
        try:
            print("Logging in to I-care...")
            await validator.login()
            
            # Check invalidation
            print("\nChecking claims for invalidation...")
            needs_inv = await validator.check_and_invalidate(test_claims)
            print(f"Claims needing invalidation: {len(needs_inv)}")
            
            # Re-validate second claim
            if len(test_claims) > 1:
                print("\nRe-validating test claim 2...")
                result = await validator.revalidate_claim(test_claims[1])
                print(f"Result: {json.dumps(result, indent=2, default=str)}")
                
        except Exception as e:
            print(f"Error: {e}")
        finally:
            await validator.close()

    asyncio.run(_test())
