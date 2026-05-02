"""
I-geme GlobeMed Visa / Iqama Validator
========================================
Logs into https://i-geme.globemedsaudi.com/forms/frmservlet?config=igeme
Searches patient by Iqama number and extracts:
  - Visa / Iqama status (VALID / EXPIRED / NOT_FOUND)
  - ADMISSION DATE VALIDATION ONLY (primary purpose)

Also supports legacy I-care URL as fallback:
  http://i-care.globemedsaudi.com:8031/draw_menu.cfm
"""

import asyncio
import os
from datetime import datetime
from typing import Optional
from playwright.async_api import async_playwright, Page, Browser
from playwright_stealth import stealth_async
from dotenv import load_dotenv

load_dotenv()


# ── Date helpers ──────────────────────────────────────

def _parse_date(s: str) -> Optional[datetime]:
    """Parse DD/MM/YYYY, YYYY-MM-DD, MM/DD/YYYY flexibly."""
    if not s:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%m/%d/%Y", "%d-%m-%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(s.strip(), fmt)
        except Exception:
            continue
    return None


def _fmt(dt: Optional[datetime]) -> str:
    return dt.strftime("%d/%m/%Y") if dt else ""


# ─────────────────────────────────────────────────────
#  I-GEME VALIDATOR - ADMISSION DATE FOCUS
# ─────────────────────────────────────────────────────

class IgemeValidator:
    """
    Playwright automation for I-geme (GlobeMed) portal.
    PRIMARY PURPOSE: Validate admission date only.
    Secondary: Visa/Iqama status for reference.
    """

    IGEME_URL = os.getenv(
        "IGEME_URL",
        "https://i-geme.globemedsaudi.com/forms/frmservlet?config=igeme"
    )
    ICARE_URL = os.getenv(
        "ICARE_URL",
        "http://i-care.globemedsaudi.com:8031/draw_menu.cfm"
    )
    USERNAME  = os.getenv("IGEME_USERNAME", "")
    PASSWORD  = os.getenv("IGEME_PASSWORD", "")

    # I-geme Oracle Forms selectors
    SEL = {
        # Login page
        "user_field":    "input[name='username'], input[id*='user'], #fld_user",
        "pass_field":    "input[name='password'], input[type='password'], #fld_pass",
        "login_btn":     "input[type='submit'], button[type='submit'], #btn_login, .login-btn",

        # After login — patient search
        "search_iqama":  "input[name*='iqama'], input[name*='IQAMA'], input[placeholder*='Iqama'], "
                         "input[placeholder*='إقامة'], #fld_iqama",
        "search_btn":    "input[value*='Search'], input[value*='بحث'], button[name*='search'], "
                         "#btn_search",

        # Result fields - ADMISSION DATE FOCUS
        "admission_date": "[name*='admission'], [name*='ADMISSION'], [name*='admit_date'], "
                          "[name*='ADMIT'], .admission-date, td:contains('Admission'), "
                          "td:contains('الدخول'), td:contains('تاريخ الدخول')",
        "visa_status":   "[name*='visa_status'], [name*='STATUS'], .visa-status, td.status",
        "visa_start":    "[name*='start_date'], [name*='START'], [name*='DOA'], .visa-start, "
                         "td:contains('Start'), td:contains('بداية')",
        "visa_expiry":   "[name*='expiry'], [name*='EXPIRY'], [name*='END'], .visa-expiry, "
                         "td:contains('Expiry'), td:contains('انتهاء')",
        "patient_name":  "[name*='patient_name'], [name*='NAME'], .patient-name",
        "iqama_result":  "[name*='iqama_no'], [name*='ID_NO'], .iqama-no",
    }

    def __init__(self):
        self._playwright = None
        self.browser: Optional[Browser] = None
        self.page: Optional[Page] = None
        self._logged_in = False
        self._use_icare  = False  # fallback flag

    async def launch(self):
        self._playwright = await async_playwright().start()
        self.browser = await self._playwright.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-blink-features=AutomationControlled"],
        )
        ctx = await self.browser.new_context(
            viewport={"width": 1280, "height": 800},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            ignore_https_errors=True,  # I-care uses HTTP
        )
        self.page = await ctx.new_page()
        await stealth_async(self.page)

    async def login(self):
        """Login to I-geme (falls back to I-care if I-geme unreachable)."""
        if not self.USERNAME or self.USERNAME in ("", "your_igeme_username"):
            raise ValueError("IGEME_USERNAME not set in .env")

        # Try new I-geme first
        success = await self._login_to(self.IGEME_URL)
        if not success:
            print("[IgemeValidator] I-geme unreachable — trying legacy I-care URL")
            success = await self._login_to(self.ICARE_URL)
            self._use_icare = success

        if not success:
            raise ValueError("I-geme: cannot reach portal — check network/credentials")

        self._logged_in = True

    async def _login_to(self, url: str) -> bool:
        try:
            await self.page.goto(url, wait_until="networkidle", timeout=20000)
            await asyncio.sleep(2)
        except Exception as e:
            print(f"[IgemeValidator] navigation error: {e}")
            return False

        # Check login form is present
        user_field = await self._try_sel(self.SEL["user_field"])
        if not user_field:
            # May already be logged in (session cookie) or no login page
            return True

        await user_field.fill(self.USERNAME)
        await asyncio.sleep(0.3)

        pass_field = await self._try_sel(self.SEL["pass_field"])
        if pass_field:
            await pass_field.fill(self.PASSWORD)
            await asyncio.sleep(0.3)

        login_btn = await self._try_sel(self.SEL["login_btn"])
        if login_btn:
            await login_btn.click()
        else:
            await self.page.keyboard.press("Enter")

        await asyncio.sleep(3)
        return True

    # ─────────────────────────────────────────────
    #  PRIMARY: VALIDATE ADMISSION DATE ONLY
    # ─────────────────────────────────────────────

    async def validate_admission_date(self, iqama: str, expected_admission_date: str = None) -> dict:
        """
        PRIMARY FUNCTION: Validate admission date only.
        Search I-geme by Iqama number, extract admission date.
        
        Args:
            iqama: Patient Iqama number
            expected_admission_date: Expected admission date to validate against (DD/MM/YYYY)
        
        Returns:
            dict with: admission_date, admission_date_valid, matches_expected, status
        """
        if not self._logged_in:
            return {"status": "NOT_LOGGED_IN", "admission_date": "", "admission_date_valid": False}

        if not iqama or len(iqama) < 5:
            return {
                "status": "INVALID_INPUT",
                "admission_date": "",
                "admission_date_valid": False,
                "iqama": iqama,
            }

        try:
            # Try to find and fill the Iqama search field
            search_field = await self._try_sel(self.SEL["search_iqama"])

            if not search_field:
                # Page may need navigation — try refreshing to home
                await self.page.goto(
                    self.ICARE_URL if self._use_icare else self.IGEME_URL,
                    wait_until="networkidle", timeout=15000
                )
                await asyncio.sleep(1.5)
                search_field = await self._try_sel(self.SEL["search_iqama"])

            if not search_field:
                return {
                    "status": "SELECTOR_NOT_FOUND",
                    "admission_date": "",
                    "admission_date_valid": False,
                    "iqama": iqama,
                }

            await search_field.triple_click()
            await search_field.type(iqama, delay=60)
            await asyncio.sleep(0.4)

            btn = await self._try_sel(self.SEL["search_btn"])
            if btn:
                await btn.click()
            else:
                await self.page.keyboard.press("Enter")

            await asyncio.sleep(3)

            # Extract admission date (PRIMARY FIELD)
            admission_txt = await self._read(self.SEL["admission_date"])

            # Also get visa status for reference
            status_txt = await self._read(self.SEL["visa_status"])

            # If no result found at all
            if not admission_txt and not status_txt:
                return {
                    "status": "NOT_FOUND",
                    "admission_date": "",
                    "admission_date_valid": False,
                    "iqama": iqama,
                    "source": "IGEME",
                }

            # Parse admission date
            admission_dt = _parse_date(admission_txt)

            # Validate admission date
            admission_valid = admission_dt is not None

            # Check if matches expected date
            matches_expected = None
            date_mismatch_detail = ""
            if expected_admission_date and admission_dt:
                expected_dt = _parse_date(expected_admission_date)
                if expected_dt:
                    matches_expected = admission_dt == expected_dt
                    if not matches_expected:
                        date_mismatch_detail = (
                            f"Expected: {expected_admission_date}, "
                            f"Found: {_fmt(admission_dt)}"
                        )

            # Visa status for reference only
            status_clean = (status_txt or "").strip().upper() if status_txt else ""

            return {
                "status": "FOUND" if admission_valid else "NOT_FOUND",
                "admission_date": _fmt(admission_dt),
                "admission_date_dt": admission_dt,
                "admission_date_valid": admission_valid,
                "expected_admission_date": expected_admission_date,
                "matches_expected": matches_expected,
                "date_mismatch_detail": date_mismatch_detail,
                "iqama": iqama,
                "visa_status": status_clean,  # Reference only
                "source": "ICARE" if self._use_icare else "IGEME",
            }

        except Exception as e:
            print(f"[IgemeValidator] error for {iqama}: {e}")
            return {
                "status": f"ERROR:{str(e)[:60]}",
                "admission_date": "",
                "admission_date_valid": False,
                "iqama": iqama,
            }

    # ─────────────────────────────────────────────
    #  LEGACY: Full patient validation (deprecated)
    # ─────────────────────────────────────────────

    async def validate_patient(self, iqama: str) -> dict:
        """
        DEPRECATED: Use validate_admission_date() instead.
        Kept for backward compatibility only.
        """
        return await self.validate_admission_date(iqama)

    async def _try_sel(self, chain: str):
        for sel in [s.strip() for s in chain.split(",")]:
            try:
                el = await self.page.query_selector(sel)
                if el and await el.is_visible():
                    return el
            except Exception:
                continue
        return None

    async def _read(self, chain: str) -> str:
        el = await self._try_sel(chain)
        if el:
            val = await el.get_attribute("value") or await el.text_content() or ""
            return val.strip()
        return ""

    async def close(self):
        if self.browser:
            await self.browser.close()
        if self._playwright:
            await self._playwright.stop()


# ─────────────────────────────────────────────────────
#  MOCK FALLBACK (when portal unreachable / no selectors)
# ─────────────────────────────────────────────────────

def _mock_result(iqama: str, source: str = "MOCK") -> dict:
    """Deterministic mock result for testing without live portal."""
    from datetime import timedelta
    import hashlib

    valid_flag = bool(iqama and len(iqama) >= 5)
    seed = int(hashlib.md5(iqama.encode()).hexdigest()[:8], 16) if iqama else 0

    if valid_flag:
        days_ago  = seed % 300     # start date: 0–300 days ago
        days_left = 30 + seed % 300  # expiry: 30–330 days from now
        start_dt  = datetime.today() - timedelta(days=days_ago)
        expiry_dt = datetime.today() + timedelta(days=days_left)
        valid     = True
        status    = "VALID"
    else:
        start_dt  = None
        expiry_dt = datetime.today() - timedelta(days=seed % 180 + 1)
        valid     = False
        status    = "EXPIRED"

    return {
        "status":         status,
        "valid":          valid,
        "iqama":          iqama,
        "start_date":     _fmt(start_dt),
        "expiry_date":    _fmt(expiry_dt),
        "visa_start_dt":  start_dt,
        "visa_expiry_dt": expiry_dt,
        "source":         source,
    }


# ─────────────────────────────────────────────────────
#  STANDALONE TEST
# ─────────────────────────────────────────────────────

if __name__ == "__main__":
    import json

    async def _test():
        v = IgemeValidator()
        print("Launching browser…")
        await v.launch()
        try:
            print("Logging in…")
            await v.login()
            print("Validating admission date for test Iqama…")
            result = await v.validate_admission_date("2123456789", expected_admission_date="01/01/2025")
            print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        except Exception as e:
            print(f"Error: {e}")
            # Show mock result
            print("\nMock fallback:")
            print(json.dumps(_mock_result("2123456789"), ensure_ascii=False, indent=2, default=str))
        finally:
            await v.close()

    asyncio.run(_test())
