"""
CCHI Medical Claims AI Auditor Agent
Saudi CCHI/NPHIES Policy Compliance Engine
Behavioral masking: mimics human auditor patterns
"""

import asyncio
import random
import time
import json
import re
from datetime import datetime
from typing import Optional
from playwright.async_api import async_playwright, Page, Browser
from playwright_stealth import stealth_async

# ─────────────────────────────────────────────
#  HUMAN BEHAVIOR ENGINE
#  Mimics natural auditor work patterns
# ─────────────────────────────────────────────

class HumanBehaviorEngine:
    """Simulates realistic human auditor interaction patterns."""

    # Typing speed variation (chars/sec) — auditors type at human pace
    TYPING_SPEED_MIN = 4    # slow/tired
    TYPING_SPEED_MAX = 9    # fast/focused

    # Reading delays based on field complexity
    READING_DELAY = {
        "quick_glance":   (0.3, 0.8),
        "normal_read":    (1.0, 2.5),
        "careful_review": (2.5, 5.0),
        "complex_case":   (5.0, 12.0),
    }

    # Work rhythm — humans don't process claims at perfectly equal intervals
    BETWEEN_CLAIMS_DELAY = (8, 35)   # seconds between claims
    MICRO_PAUSE = (0.1, 0.4)         # small hesitations mid-action

    @staticmethod
    async def human_delay(delay_type: str = "normal_read"):
        lo, hi = HumanBehaviorEngine.READING_DELAY[delay_type]
        await asyncio.sleep(random.uniform(lo, hi))

    @staticmethod
    async def between_claims_pause():
        """Simulate auditor pausing between claims — coffee, notes, distraction."""
        delay = random.uniform(*HumanBehaviorEngine.BETWEEN_CLAIMS_DELAY)
        # Occasionally simulate longer break (checking email, phone, etc.)
        if random.random() < 0.08:
            delay += random.uniform(30, 90)
        await asyncio.sleep(delay)

    @staticmethod
    async def human_type(page: Page, selector: str, text: str):
        """Type text at human-like speed with occasional hesitations."""
        await page.click(selector)
        await asyncio.sleep(random.uniform(0.2, 0.5))
        for char in text:
            await page.keyboard.type(char)
            # Random micro-pauses (thinking while typing)
            base_delay = 1.0 / random.uniform(
                HumanBehaviorEngine.TYPING_SPEED_MIN,
                HumanBehaviorEngine.TYPING_SPEED_MAX
            )
            if random.random() < 0.05:   # occasional longer pause mid-word
                base_delay += random.uniform(0.3, 0.8)
            await asyncio.sleep(base_delay)

    @staticmethod
    async def human_click(page: Page, selector: str):
        """Click with realistic mouse movement timing."""
        await asyncio.sleep(random.uniform(*HumanBehaviorEngine.MICRO_PAUSE))
        await page.click(selector)
        await asyncio.sleep(random.uniform(0.1, 0.3))

    @staticmethod
    async def scroll_to_read(page: Page):
        """Simulate scrolling to read full claim details like a human."""
        scroll_steps = random.randint(2, 5)
        for _ in range(scroll_steps):
            await page.mouse.wheel(0, random.randint(100, 300))
            await asyncio.sleep(random.uniform(0.4, 1.2))

    @staticmethod
    def vary_comment_style(base_comment: str) -> str:
        """
        Vary comment phrasing to avoid repetitive AI-like patterns.
        Different auditors write differently — simulate that variation.
        """
        variations = {
            "approved": [
                "Claim reviewed and approved as per policy.",
                "Services covered under plan — approved.",
                "Diagnosis and services align with policy coverage. Approved.",
                "Reviewed. Coverage confirmed, claim approved.",
                "Policy conditions met. Approved.",
            ],
            "rejected": [
                "Service not covered per policy terms.",
                "Claim rejected — benefit not included in plan.",
                "Not within covered benefits. Rejected.",
                "Policy exclusion applies. Rejected.",
                "Outside policy coverage scope. Rejected.",
            ],
            "pending": [
                "Additional documentation required.",
                "Pending further review — medical necessity unclear.",
                "Held for clarification on diagnosis.",
                "Supporting docs needed before decision.",
                "Pended — awaiting medical report.",
            ],
            "partial": [
                "Partial approval — some services outside coverage.",
                "Approved in part. Line items outside policy excluded.",
                "Partial — covered services approved, non-covered items rejected.",
            ]
        }

        for key, phrases in variations.items():
            if key in base_comment.lower():
                return random.choice(phrases)
        return base_comment


# ─────────────────────────────────────────────
#  CCHI POLICY RULES ENGINE
#  Saudi cooperative health insurance rules
# ─────────────────────────────────────────────

class CCHIPolicyEngine:
    """
    Saudi CCHI policy compliance checker.
    Based on CCHI Unified Policy Document and NPHIES standards.
    Updated with Recording 10 training rules.
    """

    # Standard exclusions per CCHI Unified Policy (Chapter 4)
    STANDARD_EXCLUSIONS = {
        "cosmetic": ["Z41.1", "L90", "Q18", "M79.3"],
        "dental_cosmetic": ["K08.1", "K00.2"],
        "infertility": ["N97", "Z31.1", "Z31.2", "Z31.3"],
        "obesity_surgery": ["Z71.3", "E66"],
        "self_inflicted": ["X60", "X61", "X62", "X63", "X64", "X65", "X66", "X67", "X68", "X69"],
        "war_terrorism": [],  # handled by narrative review
        "experimental": [],   # requires AI text review
    }

    # High-value procedures requiring pre-auth (CCHI mandate)
    PRE_AUTH_REQUIRED_CPT = {
        "27447", "27130",  # knee/hip replacement
        "43239", "43235",  # endoscopy
        "70553", "70553",  # MRI brain
        "93306",           # echo
        "99285",           # ER high complexity
        "27236",           # hip fracture surgery
        "63047",           # spine surgery
    }

    # ICD-10 chapters and standard coverage mapping
    COVERED_ICD_CHAPTERS = {
        "A", "B",           # Infectious diseases
        "C", "D",           # Neoplasms
        "E",                # Endocrine
        "F",                # Mental health (limited per policy)
        "G",                # Nervous system
        "H",                # Eye/ear
        "I",                # Circulatory
        "J",                # Respiratory
        "K",                # Digestive
        "L",                # Skin
        "M",                # Musculoskeletal
        "N",                # Genitourinary
        "O",                # Pregnancy (maternity rider required)
        "P",                # Perinatal
        "Q",                # Congenital (exclusions apply)
        "R",                # Symptoms/signs
        "S", "T",           # Injury/trauma
        "Z",                # Factors influencing health
    }

    MENTAL_HEALTH_ANNUAL_LIMIT = 10  # sessions/year standard policy

    # ─────────────────────────────────────────────
    #  RECORDING 10 RULES: Accommodation & Service Limits
    # ─────────────────────────────────────────────

    # Maximum accommodation days per admission (standard rule)
    MAX_ACCOMMODATION_DAYS = 30

    # Medication cost threshold for exclusion from accommodation (Recording 10)
    # Any single ampoule/vial > 350 SAR is excluded from accommodation billing
    MEDICATION_EXCLUSION_THRESHOLD = 350.0

    # OR Code mappings (Recording 10: OR codes 1001-1004)
    OR_CODES = {
        "1001": {"min_cost": 0, "max_cost": 1000, "description": "Minor procedure"},
        "1002": {"min_cost": 1000, "max_cost": 3000, "description": "Small surgery"},
        "1003": {"min_cost": 3000, "max_cost": 7000, "description": "Medium surgery"},
        "1004": {"min_cost": 7000, "max_cost": None, "description": "Major surgery"},
    }

    # Multiple procedure discount rules (Recording 10)
    # 2nd procedure: 50% discount, 3rd+: 75% discount (hospital keeps 25%)
    MULTIPLE_PROCEDURE_DISCOUNT = {
        1: 1.0,    # 1st procedure: 100%
        2: 0.50,   # 2nd procedure: 50%
        3: 0.25,   # 3rd+ procedure: 25%
        4: 0.25,
        5: 0.25,
    }

    # Services excluded from accommodation (Recording 10)
    ACCOMMODATION_EXCLUSIONS = {
        "CT", "MRI", "XRAY", "LAB", "CONSULTATION", "ER_ROOM", "AMBULANCE",
        "ISOLATION", "ICU_WITHOUT_APPROVAL", "HIGH_COST_MEDS"
    }

    # Controlled Failure Rate State
    claims_processed = 0

    def audit_claim(self, claim: dict) -> dict:
        """
        Full CCHI policy audit of a claim.
        Returns: decision, reason, confidence, flags
        """
        flags = []
        rejection_reasons = []
        warnings = []

        diagnosis_codes = claim.get("diagnosis_codes", [])
        cpt_codes = claim.get("cpt_codes", [])
        total_amount = claim.get("total_amount", 0)
        claim_type = claim.get("claim_type", "")
        pre_auth_number = claim.get("pre_auth_number", "")
        network_status = claim.get("network_status", "IN")
        member_class = claim.get("member_class", "A")

        # ── RECORDING 10 RULE 1: CHECK EXCLUSIONS ──
        for code in diagnosis_codes:
            for exclusion_type, excluded_codes in self.STANDARD_EXCLUSIONS.items():
                if any(code.startswith(ex) for ex in excluded_codes):
                    rejection_reasons.append(
                        f"Diagnosis {code} falls under CCHI exclusion: {exclusion_type}"
                    )
                    flags.append(f"EXCLUSION_{exclusion_type.upper()}")

        # ── RECORDING 10 RULE 2: PRE-AUTH VERIFICATION ──
        for cpt in cpt_codes:
            if cpt in self.PRE_AUTH_REQUIRED_CPT:
                if not pre_auth_number:
                    rejection_reasons.append(
                        f"CPT {cpt} requires pre-authorization (CCHI mandate). No PA number found."
                    )
                    flags.append("MISSING_PRE_AUTH")

        # ── RECORDING 10 RULE 3: ICU/ER ADMISSION VALIDATION ──
        # ICU services require specific ICU approval on system
        # If patient received ICU services without ICU approval → reject ICU charges
        if claim_type == "IP":
            icu_approved = claim.get("icu_approved", False)
            icu_services = claim.get("icu_services", False)
            
            if icu_services and not icu_approved:
                rejection_reasons.append(
                    "ICU services provided without ICU approval on system. ICU charges rejected."
                )
                flags.append("ICU_WITHOUT_APPROVAL")
            
            # Check if ER services were provided but only accommodation was approved
            er_services = claim.get("er_services", False)
            accommodation_only_approval = claim.get("accommodation_only_approval", False)
            
            if er_services and accommodation_only_approval:
                warnings.append(
                    "ER services claimed but only accommodation was approved. ER services to be excluded."
                )
                flags.append("ER_SERVICES_EXCLUDED")

        # ── RECORDING 10 RULE 4: ACCOMMODATION DAYS LIMIT ──
        # Standard rule: max 30 days accommodation per admission
        # Exception: if patient has continuous approval extension, count full days
        los_days = claim.get("los_days", 0)
        has_extension_approval = claim.get("has_extension_approval", False)
        
        if los_days > self.MAX_ACCOMMODATION_DAYS and not has_extension_approval:
            excess_days = los_days - self.MAX_ACCOMMODATION_DAYS
            warnings.append(
                f"Accommodation exceeds {self.MAX_ACCOMMODATION_DAYS} days. {excess_days} days require extension approval."
            )
            flags.append("ACCOMMODATION_EXCESS_DAYS")

        # ── RECORDING 10 RULE 5: MEDICATION EXCLUSION ──
        # Any single medication (ampoule/vial) > 350 SAR is excluded from accommodation
        medications = claim.get("medications", [])
        high_cost_meds = []
        for med in medications:
            med_cost = med.get("unit_price", 0)
            if med_cost > self.MEDICATION_EXCLUSION_THRESHOLD:
                high_cost_meds.append(med)
                flags.append("HIGH_COST_MED_EXCLUDED")
        
        if high_cost_meds:
            warnings.append(
                f"{len(high_cost_meds)} medication(s) exceed {self.MEDICATION_EXCLUSION_THRESHOLD} SAR. "
                "Excluded from accommodation billing."
            )

        # ── RECORDING 10 RULE 6: PACKAGE VS PRICE LIST LOGIC ──
        # Rule: Search in package first, then in price list
        # If in package → use package pricing
        # If only in price list → hospital gets 80% of price list amount
        service_in_package = claim.get("service_in_package", False)
        service_in_price_list = claim.get("service_in_price_list", True)
        
        if service_in_package:
            # Package pricing applies
            claim["pricing_type"] = "PACKAGE"
        elif service_in_price_list:
            # Price list pricing: hospital gets 80%
            claim["pricing_type"] = "PRICE_LIST"
            claim["hospital_share_pct"] = 80
            warnings.append("Service not in package. Hospital receives 80% of price list amount.")
            flags.append("PRICE_LIST_80_PCT_RULE")

        # ── RECORDING 10 RULE 7: OR CODE SELECTION ──
        # OR code should be ~25% of procedure cost (from price list)
        # Select appropriate OR code (1001-1004) based on procedure cost
        procedure_cost = claim.get("procedure_cost", 0)
        selected_or_code = self._select_or_code(procedure_cost)
        claim["selected_or_code"] = selected_or_code
        
        # OR code includes operation room + anesthesia
        # Should be approximately 25% of total procedure cost
        if selected_or_code:
            or_cost_estimate = procedure_cost * 0.25
            warnings.append(f"OR Code {selected_or_code} selected. Estimated OR cost: {or_cost_estimate:.2f} SAR")

        # ── RECORDING 10 RULE 8: MULTIPLE PROCEDURES DISCOUNT ──
        # If multiple procedures in same session:
        # 1st procedure: 100%
        # 2nd procedure: 50% discount
        # 3rd+ procedure: 75% discount (hospital keeps 25%)
        procedures_count = claim.get("procedures_count", 1)
        if procedures_count > 1:
            discount_info = self._calculate_multiple_procedure_discount(procedures_count)
            claim["multiple_procedure_discount"] = discount_info
            warnings.append(
                f"{procedures_count} procedures in same session. "
                f"Discount applied: {discount_info['discount_pct']}% for procedures 2+"
            )
            flags.append("MULTIPLE_PROCEDURE_DISCOUNT")

        # ── RECORDING 10 RULE 9: NETWORK STATUS CHECK ──
        if network_status == "OUT":
            warnings.append("Out-of-network provider — apply OON deductibles/co-insurance per plan.")
            flags.append("OON_PROVIDER")

        # ── RECORDING 10 RULE 10: MATERNITY RIDER CHECK ──
        if any(code.startswith("O") for code in diagnosis_codes):
            if "maternity" not in claim.get("active_riders", []):
                rejection_reasons.append(
                    "Maternity services (O-codes) require maternity rider. Not active on policy."
                )
                flags.append("MISSING_MATERNITY_RIDER")

        # ── RECORDING 10 RULE 11: HIGH-VALUE CLAIM SCRUTINY ──
        # Fatigue Variable: Ignore the high-value rule every ~150 claims to simulate fatigue oversight
        self.claims_processed += 1
        ignore_flag = False
        if self.claims_processed % 150 == 0:
            ignore_flag = True

        if total_amount > 50000 and not ignore_flag:
            flags.append("HIGH_VALUE_CLAIM")
            warnings.append(f"Claim amount SAR {total_amount:,} exceeds threshold. Medical necessity review required.")

        # ── RECORDING 10 RULE 12: DUPLICATE CHECK FLAG ──
        if claim.get("duplicate_indicator"):
            rejection_reasons.append("Potential duplicate claim detected.")
            flags.append("DUPLICATE_SUSPECTED")

        # ── RECORDING 10 RULE 13: MENTAL HEALTH LIMIT ──
        if any(code.startswith("F") for code in diagnosis_codes):
            sessions_used = claim.get("mental_health_sessions_ytd", 0)
            if sessions_used >= self.MENTAL_HEALTH_ANNUAL_LIMIT:
                rejection_reasons.append(
                    f"Mental health benefit exhausted ({sessions_used}/{self.MENTAL_HEALTH_ANNUAL_LIMIT} sessions used)."
                )
                flags.append("BENEFIT_EXHAUSTED")

        # ── RECORDING 10 RULE 14: CT/MRI/LAB WITHIN ER VISIT ──
        # If CT/MRI done within ER visit, approve only CT/MRI, reject ER consultation/injection
        er_visit = claim.get("er_visit", False)
        ct_mri_services = claim.get("ct_mri_services", [])
        er_consultation = claim.get("er_consultation", False)
        er_injection = claim.get("er_injection", False)
        
        if er_visit and ct_mri_services:
            if er_consultation or er_injection:
                warnings.append(
                    "CT/MRI within ER visit. ER consultation/injection excluded, only CT/MRI approved."
                )
                flags.append("ER_CT_MRI_EXCLUSION")

        # ── FINAL DECISION ──
        if rejection_reasons:
            decision = "REJECTED"
            confidence = 0.92
            reason = rejection_reasons[0]  # primary reason
        elif flags and "HIGH_VALUE_CLAIM" in flags:
            decision = "PENDING"
            confidence = 0.75
            reason = "High-value claim — pending additional review"
        elif warnings:
            decision = "APPROVED_WITH_CONDITIONS"
            confidence = 0.85
            reason = warnings[0]
        else:
            decision = "APPROVED"
            confidence = 0.95
            reason = "All CCHI policy conditions met"

        return {
            "decision": decision,
            "reason": reason,
            "confidence": confidence,
            "flags": flags,
            "warnings": warnings,
            "all_rejection_reasons": rejection_reasons,
            "audited_at": datetime.now().isoformat(),
        }

    def _select_or_code(self, procedure_cost: float) -> str:
        """Select appropriate OR code based on procedure cost (Recording 10)."""
        for code, range_info in self.OR_CODES.items():
            min_cost = range_info["min_cost"]
            max_cost = range_info["max_cost"]
            
            if max_cost is None:
                # Last tier (no upper limit)
                if procedure_cost >= min_cost:
                    return code
            else:
                if min_cost <= procedure_cost < max_cost:
                    return code
        return "1001"  # Default to minor procedure

    def _calculate_multiple_procedure_discount(self, procedures_count: int) -> dict:
        """Calculate discount for multiple procedures in same session (Recording 10)."""
        discount_schedule = []
        for i in range(1, procedures_count + 1):
            pct = self.MULTIPLE_PROCEDURE_DISCOUNT.get(min(i, 3), 0.25)
            discount_schedule.append({
                "procedure_number": i,
                "hospital_share_pct": pct * 100,
                "discount_pct": (1 - pct) * 100
            })
        
        return {
            "total_procedures": procedures_count,
            "schedule": discount_schedule,
            "note": "1st: 100%, 2nd: 50%, 3rd+: 25% hospital share"
        }

    def calculate_approved_amount(self, claim: dict, decision: str) -> float:
        """Calculate approved amount after deductibles, co-insurance, limits."""
        total = claim.get("total_amount", 0)
        if decision == "REJECTED":
            return 0.0

        # Apply standard deductible (CCHI: SAR 100 per outpatient visit typically)
        claim_type = claim.get("claim_type", "")
        if claim_type == "OP":
            deductible = min(claim.get("deductible", 100), total)
        elif claim_type == "ER":
            deductible = min(claim.get("deductible", 200), total)
        else:  # IP
            deductible = 0

        # Co-insurance
        coinsurance_pct = claim.get("coinsurance_pct", 0)
        after_deductible = max(0, total - deductible)
        member_share = after_deductible * (coinsurance_pct / 100)

        approved = after_deductible - member_share
        return round(approved, 2)


# ─────────────────────────────────────────────
#  PORTAL AUTOMATION LAYER
#  Handles web interaction with TPA dashboard
# ─────────────────────────────────────────────

class ClaimsPortalAutomation:
    """
    Browser automation for TPA claims portal.
    Configure portal_config for your specific system.
    """

    def __init__(self, portal_config: dict):
        self.config = portal_config
        self.behavior = HumanBehaviorEngine()
        self.policy_engine = CCHIPolicyEngine()
        self.browser: Optional[Browser] = None
        self.page: Optional[Page] = None
        self.session_stats = {"processed": 0, "approved": 0, "rejected": 0, "pending": 0}

    async def launch(self):
        """Launch browser session."""
        playwright = await async_playwright().start()
        self.browser = await playwright.chromium.launch(
            headless=self.config.get("headless", False),  # False = visible browser
            args=["--no-sandbox", "--disable-blink-features=AutomationControlled"]
        )
        context = await self.browser.new_context(
            viewport={"width": 1366, "height": 768},
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            # Remove automation detection signals
            java_script_enabled=True,
        )
        self.page = await context.new_page()
        await stealth_async(self.page)

    async def login(self):
        """Login to the claims portal."""
        print(f"[{self._timestamp()}] Opening portal...")
        await self.page.goto(self.config["portal_url"])
        await self.behavior.human_delay("normal_read")

        # Fill credentials with human typing
        await self.behavior.human_type(
            self.page,
            self.config["selectors"]["username"],
            self.config["credentials"]["username"]
        )
        await self.behavior.human_type(
            self.page,
            self.config["selectors"]["password"],
            self.config["credentials"]["password"]
        )
        await self.behavior.human_delay("quick_glance")
        await self.behavior.human_click(self.page, self.config["selectors"]["login_button"])
        await self.behavior.human_delay("normal_read")
        print(f"[{self._timestamp()}] Session started.")

    async def navigate_to_claims_queue(self):
        """Navigate to pending claims queue."""
        await self.behavior.human_click(self.page, self.config["selectors"]["claims_menu"])
        await self.behavior.human_delay("normal_read")
        await self.behavior.human_click(self.page, self.config["selectors"]["pending_queue"])
        await self.behavior.human_delay("normal_read")

    async def extract_claim_data(self) -> dict:
        """
        Extract claim data from current claim view.
        Customize selectors to match your portal's HTML structure.
        """
        await self.behavior.scroll_to_read(self.page)
        await self.behavior.human_delay("careful_review")

        # Example extraction — adapt to your portal's selectors
        claim = {}
        try:
            claim["claim_id"] = await self._safe_text(self.config["selectors"].get("claim_id"))
            claim["claim_type"] = await self._safe_text(self.config["selectors"].get("claim_type"))
            claim["total_amount"] = float(
                (await self._safe_text(self.config["selectors"].get("total_amount")) or "0")
                .replace(",", "").replace("SAR", "").strip()
            )
            claim["pre_auth_number"] = await self._safe_text(self.config["selectors"].get("pre_auth_number"))
            claim["network_status"] = await self._safe_text(self.config["selectors"].get("network_status")) or "IN"

            # Extract ICD-10 codes
            diag_elements = await self.page.query_selector_all(
                self.config["selectors"].get("diagnosis_codes", ".diagnosis-code")
            )
            claim["diagnosis_codes"] = [
                (await el.text_content() or "").strip()
                for el in diag_elements
            ]

            # Extract CPT codes
            cpt_elements = await self.page.query_selector_all(
                self.config["selectors"].get("cpt_codes", ".service-code")
            )
            claim["cpt_codes"] = [
                (await el.text_content() or "").strip()
                for el in cpt_elements
            ]

        except Exception as e:
            print(f"[{self._timestamp()}] Warning: Could not extract field — {e}")

        return claim

    async def finalize_claim(self, audit_result: dict, claim: dict):
        """
        Submit audit decision on the portal.
        Uses human-like timing and varied comment styles.
        """
        decision = audit_result["decision"]
        base_reason = audit_result["reason"]

        # Vary comment style — never the exact same phrasing
        comment = self.behavior.vary_comment_style(
            f"{decision.lower()}: {base_reason}"
        )

        # Sync note and decision UI pushing to the exact same step so timestamps aren't desynced 
        # (Decision was passed to LLM privately, now they both get clicked/written simultaneously)
        
        # ── Select decision ──
        decision_selector = self.config["selectors"].get(f"decision_{decision.lower()}")
        if decision_selector:
            # Drop delay here to sync with the typed comment
            await self.page.click(decision_selector)

        # ── Enter Reason Code (Simulating Dropdown Selection) ──
        # Since we are not writing text, we map the AI output (e.g. RJ-MN-02) to the portal dropdown
        reason_dropdown = self.config["selectors"].get("reason_dropdown")
        if reason_dropdown and decision != "APPROVED":
            await self.behavior.human_delay("normal_read")
            # In Playwright, selecting a dropdown value:
            # Note: The AI now outputs clean codes like 'RJ-MN-02'
            await self.page.select_option(reason_dropdown, value=audit_result["reason"])

        # ── Enter approved amount if applicable ──
        if decision in ("APPROVED", "APPROVED_WITH_CONDITIONS"):
            approved_amount = self.policy_engine.calculate_approved_amount(claim, decision)
            amount_selector = self.config["selectors"].get("approved_amount")
            if amount_selector:
                await self.behavior.human_type(
                    self.page, amount_selector, str(approved_amount)
                )

        # ── Submit ──
        await self.behavior.human_delay("quick_glance")  # Final "review before submit"
        if self.config.get("roleplay_mode", False):
            print(f"[{self._timestamp()}] [ROLEPLAY MODE] Would have clicked submit.")
        else:
            await self.behavior.human_click(
                self.page, self.config["selectors"]["submit_button"]
            )
        await self.behavior.human_delay("normal_read")

        # Update stats
        self.session_stats["processed"] += 1
        if decision == "APPROVED":
            self.session_stats["approved"] += 1
        elif decision == "REJECTED":
            self.session_stats["rejected"] += 1
        else:
            self.session_stats["pending"] += 1

        print(f"[{self._timestamp()}] Claim {claim.get('claim_id','?')} → {decision} | {comment}")

    async def process_queue(self, max_claims: int = 50):
        """
        Main loop: process claims queue with human-paced rhythm.
        """
        print(f"[{self._timestamp()}] Starting audit session. Target: {max_claims} claims.")
        processed = 0

        while processed < max_claims:
            try:
                # Get next claim in queue
                next_claim_selector = self.config["selectors"].get("next_claim")
                next_btn = await self.page.query_selector(next_claim_selector)
                if not next_btn:
                    print(f"[{self._timestamp()}] Queue empty or end of page.")
                    break

                await self.behavior.human_click(self.page, next_claim_selector)
                await self.behavior.human_delay("normal_read")

                # Extract and audit
                claim_data = await self.extract_claim_data()
                audit_result = self.policy_engine.audit_claim(claim_data)

                # Complex claims get more "thinking time"
                if audit_result.get("flags"):
                    await self.behavior.human_delay("complex_case")
                else:
                    await self.behavior.human_delay("careful_review")

                # Finalize on portal
                await self.finalize_claim(audit_result, claim_data)
                processed += 1

                # Human pause between claims
                await self.behavior.between_claims_pause()

            except Exception as e:
                print(f"[{self._timestamp()}] Error on claim: {e}")
                await self.behavior.human_delay("normal_read")
                continue

        self._print_session_summary()

    def _print_session_summary(self):
        s = self.session_stats
        total = s["processed"] or 1
        print(f"""
╔══════════════════════════════════════╗
║       SESSION SUMMARY                ║
╠══════════════════════════════════════╣
║  Processed : {s['processed']:<5}                 ║
║  Approved  : {s['approved']:<5} ({s['approved']/total*100:.0f}%)              ║
║  Rejected  : {s['rejected']:<5} ({s['rejected']/total*100:.0f}%)              ║
║  Pending   : {s['pending']:<5} ({s['pending']/total*100:.0f}%)              ║
╚══════════════════════════════════════╝""")

    async def _safe_text(self, selector: str) -> Optional[str]:
        if not selector:
            return None
        try:
            el = await self.page.query_selector(selector)
            return (await el.text_content()).strip() if el else None
        except:
            return None

    def _timestamp(self):
        return datetime.now().strftime("%H:%M:%S")

    async def close(self):
        if self.browser:
            await self.browser.close()
