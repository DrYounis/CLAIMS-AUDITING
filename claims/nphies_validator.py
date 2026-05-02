"""
NPHIES Portal Validator — Real SSO Integration
================================================
Login via Keycloak SSO → portal.nphies.sa
Extracts: approval number, coverage dates, patient Iqama
Checks: Attachments, Admission/Discharge Dates with File #
"""

import asyncio
import os
from datetime import datetime
from typing import Optional, Dict, List
from playwright.async_api import async_playwright, Page, Browser
from playwright_stealth import stealth_async
from dotenv import load_dotenv

load_dotenv()


class NPHIESValidator:
    """Validates medical claims on NPHIES portal via Keycloak SSO."""

    # ── Real URLs ──────────────────────────────────────
    SSO_URL    = (
        "https://sso.nphies.sa/auth/realms/sehaticoreprod/protocol/openid-connect/auth"
        "?client_id=community"
        "&redirect_uri=https%3A%2F%2Fportal.nphies.sa%2Fcommunity%2Fsolutions%2Flist"
        "&response_type=code&scope=openid&ui_locales=en"
    )
    PORTAL_URL = "https://portal.nphies.sa/community/solutions/list"

    USERNAME = os.getenv("NPHIES_USERNAME", "")
    PASSWORD = os.getenv("NPHIES_PASSWORD", "")

    # ── Keycloak login form selectors ──────────────────
    KC = {
        "username":  "#username",
        "password":  "#password",
        "login_btn": "#kc-login",
        "error":     "#input-error, .alert-error, .kc-feedback-text",
    }

    # ── NPHIES portal selectors (post-login) ───────────
    PORTAL = {
        "search_input":   "input[placeholder*='claim'], input[placeholder*='مطالبة'], #claim-search",
        "search_btn":     "button[type='submit'], #btn-search",
        "result_row":     "table tbody tr:first-child, .claims-row:first-child",
        "pre_auth_ref":   "td:nth-child(3), [data-field='preAuthRef']",
        "status":         "td:nth-child(4), [data-field='status']",
        "coverage_start": "td:nth-child(5), [data-field='coverageStart']",
        "coverage_end":   "td:nth-child(6), [data-field='coverageEnd']",
        "patient_id":     "td:nth-child(2), [data-field='patientId']",
        "file_number":    "[data-field='fileNumber'], .file-number, td:contains('File')",
        "admission_date": "[data-field='admissionDate'], .admission-date, td:contains('Admission')",
        "discharge_date": "[data-field='dischargeDate'], .discharge-date, td:contains('Discharge')",
        "attachments_section": "[data-field='attachments'], .attachments, #attachments, a:contains('Attachment')",
        "attachment_list": ".attachment-list, [class*='attachment'], table.attachments tbody tr",
        "attachment_file": ".attachment-file, a[href*='attachment'], .file-link",
    }

    def __init__(self):
        self._playwright = None
        self.browser: Optional[Browser] = None
        self.page: Optional[Page] = None
        self._logged_in = False

    async def launch(self):
        """Launch stealth browser."""
        self._playwright = await async_playwright().start()
        self.browser = await self._playwright.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-blink-features=AutomationControlled",
                "--disable-dev-shm-usage",
                "--disable-extensions",
            ],
        )
        ctx = await self.browser.new_context(
            viewport={"width": 1440, "height": 900},
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            locale="en-US",
        )
        self.page = await ctx.new_page()
        await stealth_async(self.page)

    async def login(self):
        """Login via NPHIES Keycloak SSO."""
        if not self.USERNAME or self.USERNAME in ("", "your_nphies_username"):
            raise ValueError("NPHIES_USERNAME not set in .env")

        # Navigate to SSO login
        await self.page.goto(self.SSO_URL, wait_until="networkidle", timeout=30000)
        await asyncio.sleep(1.5)

        # Keycloak form
        await self.page.wait_for_selector(self.KC["username"], timeout=15000)
        await self.page.fill(self.KC["username"], self.USERNAME)
        await asyncio.sleep(0.4)
        await self.page.fill(self.KC["password"], self.PASSWORD)
        await asyncio.sleep(0.3)
        await self.page.click(self.KC["login_btn"])

        # Wait for redirect to portal
        try:
            await self.page.wait_for_url("**/portal.nphies.sa/**", timeout=20000)
        except Exception:
            # Check for login error
            err = await self.page.query_selector(self.KC["error"])
            if err:
                msg = await err.text_content()
                raise ValueError(f"NPHIES login failed: {(msg or '').strip()[:100]}")
            raise ValueError("NPHIES: timed out waiting for portal after login")

        await asyncio.sleep(2)
        self._logged_in = True

    async def validate_claim(self, claim_id: str) -> dict:
        """Search NPHIES portal for claim. Returns structured result."""
        if not self._logged_in:
            return {"status": "NOT_LOGGED_IN"}

        try:
            # Navigate to solutions list if not already there
            if "solutions/list" not in self.page.url:
                await self.page.goto(self.PORTAL_URL, wait_until="networkidle", timeout=20000)
                await asyncio.sleep(1.5)

            # Find search input
            search = await self._try_selector(self.PORTAL["search_input"])
            if not search:
                return {"status": "SELECTOR_NOT_FOUND", "detail": "search_input not found"}

            await search.triple_click()
            await search.type(str(claim_id), delay=55)
            await asyncio.sleep(0.4)

            search_btn = await self._try_selector(self.PORTAL["search_btn"])
            if search_btn:
                await search_btn.click()
            else:
                await self.page.keyboard.press("Enter")

            await asyncio.sleep(3.5)

            # Read first result row
            row = await self._try_selector(self.PORTAL["result_row"])
            if not row:
                return {"status": "NOT_FOUND", "coverage_active": False, "approval_number": ""}

            approval  = await self._cell(self.PORTAL["pre_auth_ref"])
            status    = await self._cell(self.PORTAL["status"]) or "FOUND"
            cov_start = await self._cell(self.PORTAL["coverage_start"])
            cov_end   = await self._cell(self.PORTAL["coverage_end"])
            patient   = await self._cell(self.PORTAL["patient_id"])

            # Parse dates
            cov_start_dt = _parse_date(cov_start)
            cov_end_dt   = _parse_date(cov_end)
            coverage_active = None
            if cov_end_dt:
                coverage_active = cov_end_dt >= datetime.today()

            return {
                "status":           "FOUND",
                "raw_status":       status,
                "approval_number":  (approval or "").strip(),
                "patient_id":       (patient or "").strip(),
                "coverage_active":  coverage_active,
                "coverage_start":   cov_start or "",
                "coverage_end":     cov_end or "",
            }

        except Exception as e:
            return {"status": "ERROR", "error": str(e)[:150]}

    # ─────────────────────────────────────────────
    #  NEW: CHECK ATTACHMENTS
    # ─────────────────────────────────────────────

    async def check_attachments(self, claim_id: str) -> Dict:
        """
        Check NPHIES attachments for a claim.
        Returns: list of attachments found, missing, and status.
        """
        if not self._logged_in:
            return {"status": "NOT_LOGGED_IN", "attachments": [], "missing": []}

        try:
            # Navigate to claim details
            await self._navigate_to_claim(claim_id)

            # Find attachments section
            attachments_section = await self._try_selector(self.PORTAL["attachments_section"])
            if not attachments_section:
                return {
                    "status": "ATTACHMENTS_SECTION_NOT_FOUND",
                    "attachments": [],
                    "missing": ["All attachments"],
                    "claim_id": claim_id
                }

            # Click on attachments if needed
            try:
                await attachments_section.click()
                await asyncio.sleep(1.5)
            except Exception:
                pass

            # Get attachment list
            attachment_rows = await self.page.query_selector_all(self.PORTAL["attachment_list"])
            if not attachment_rows:
                # Try alternative selector
                attachment_files = await self.page.query_selector_all(self.PORTAL["attachment_file"])
                if attachment_files:
                    attachments = []
                    for f in attachment_files:
                        name = await f.text_content() or await f.get_attribute("href") or ""
                        attachments.append({
                            "name": name.strip(),
                            "status": "PRESENT"
                        })
                    return {
                        "status": "FOUND",
                        "attachments": attachments,
                        "missing": [],
                        "claim_id": claim_id
                    }
                else:
                    return {
                        "status": "NO_ATTACHMENTS_FOUND",
                        "attachments": [],
                        "missing": ["All required attachments"],
                        "claim_id": claim_id
                    }

            # Extract attachment details
            attachments = []
            for row in attachment_rows:
                cells = await row.query_selector_all("td")
                if cells:
                    name = await self._safe_text(cells[0]) if len(cells) > 0 else ""
                    file_type = await self._safe_text(cells[1]) if len(cells) > 1 else ""
                    upload_date = await self._safe_text(cells[2]) if len(cells) > 2 else ""
                    attachments.append({
                        "name": name.strip(),
                        "type": file_type.strip(),
                        "upload_date": upload_date.strip(),
                        "status": "PRESENT"
                    })
                else:
                    text = await row.text_content()
                    attachments.append({
                        "name": text.strip(),
                        "status": "PRESENT"
                    })

            return {
                "status": "FOUND",
                "attachments": attachments,
                "missing": [],
                "claim_id": claim_id
            }

        except Exception as e:
            return {
                "status": "ERROR",
                "error": str(e)[:150],
                "attachments": [],
                "missing": [],
                "claim_id": claim_id
            }

    # ─────────────────────────────────────────────
    #  NEW: CHECK ADMISSION/DISCHARGE DATES WITH FILE #
    # ─────────────────────────────────────────────

    async def check_admission_discharge_with_file(self, claim_id: str, expected_file_number: str = None) -> Dict:
        """
        Check admission and discharge dates with file number on NPHIES.
        Returns: admission_date, discharge_date, file_number, and validation status.
        """
        if not self._logged_in:
            return {"status": "NOT_LOGGED_IN"}

        try:
            # Navigate to claim details
            await self._navigate_to_claim(claim_id)

            # Extract file number
            file_number = await self._cell(self.PORTAL["file_number"])

            # Extract admission date
            admission_date = await self._cell(self.PORTAL["admission_date"])

            # Extract discharge date
            discharge_date = await self._cell(self.PORTAL["discharge_date"])

            # Parse dates
            admission_dt = _parse_date(admission_date)
            discharge_dt = _parse_date(discharge_date)

            # Validate file number match if provided
            file_number_match = True
            if expected_file_number and file_number:
                file_number_match = str(expected_file_number).strip() == str(file_number).strip()

            # Validate date consistency
            date_consistent = True
            date_issue = ""
            if admission_dt and discharge_dt:
                if discharge_dt < admission_dt:
                    date_consistent = False
                    date_issue = "Discharge date is before admission date"

            return {
                "status": "FOUND",
                "claim_id": claim_id,
                "file_number": (file_number or "").strip(),
                "file_number_match": file_number_match,
                "admission_date": admission_date or "",
                "admission_date_dt": admission_dt,
                "discharge_date": discharge_date or "",
                "discharge_date_dt": discharge_dt,
                "date_consistent": date_consistent,
                "date_issue": date_issue,
            }

        except Exception as e:
            return {
                "status": "ERROR",
                "error": str(e)[:150],
                "claim_id": claim_id
            }

    async def _navigate_to_claim(self, claim_id: str):
        """Navigate to a specific claim's details page."""
        if "solutions/list" not in self.page.url:
            await self.page.goto(self.PORTAL_URL, wait_until="networkidle", timeout=20000)
            await asyncio.sleep(1.5)

        # Find search input
        search = await self._try_selector(self.PORTAL["search_input"])
        if search:
            await search.triple_click()
            await search.type(str(claim_id), delay=55)
            await asyncio.sleep(0.4)

            search_btn = await self._try_selector(self.PORTAL["search_btn"])
            if search_btn:
                await search_btn.click()
            else:
                await self.page.keyboard.press("Enter")

            await asyncio.sleep(3.5)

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

    async def _cell(self, selector_chain: str) -> Optional[str]:
        el = await self._try_selector(selector_chain)
        return (await el.text_content() or "").strip() if el else None

    async def _safe_text(self, element) -> str:
        return (await element.text_content() or "").strip() if element else ""

    async def close(self):
        if self.browser:
            await self.browser.close()
        if self._playwright:
            await self._playwright.stop()


# ── Date helper ───────────────────────────────────────

def _parse_date(s: str) -> Optional[datetime]:
    if not s:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%m/%d/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(s.strip(), fmt)
        except Exception:
            continue
    return None
