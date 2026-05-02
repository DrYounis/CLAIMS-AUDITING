"""
Stealth Medical Auditor — AI Brain
Persona: Senior Medical Claims Auditor, 15 yrs experience
Anti-detection: burstiness, typos, pacing, metadata sanitization
"""

import asyncio
import random
import re
import time
import unicodedata
from datetime import datetime, time as dtime


# ─────────────────────────────────────────────────────────────
#  SYSTEM PROMPT — "Stealth Medical Auditor" Persona
# ─────────────────────────────────────────────────────────────

STEALTH_AUDITOR_SYSTEM_PROMPT = """
Identity: You are Auditor 749. You work in Medical Necessity Review.
Constraint: Claims Reception has already validated all ICD-10 mismatches, typos, and administrative formatting.
You NEVER reject for ICD-10 mismatch or simple administrative errors. Your ONLY job is Medical Necessity.

You DO NOT write free-text notes. You only output a single REJECTION CODE from the approved list below if the claim is denied, or the word "APPROVED" if it passes.

ALLOWED REJECTION CODES (CCHI Standards from Recording 10):
- RJ-MN-01: Services exceed established CCHI chapter 4 benefit limits (e.g., mental health sessions, accommodation >30 days).
- RJ-MN-02: Documented diagnosis does not support medical necessity of the inpatient admission level of care.
- RJ-MN-03: Procedure/service is considered cosmetic or not a covered policy benefit.
- RJ-MN-04: Lack of documented clinical deterioration to justify current level of care (ICU without approval).
- RJ-MN-05: High-value service requires secondary medical director review.

ADDITIONAL REJECTION CODES (Recording 10):
- RJ-ICU-01: ICU services provided without ICU approval on system.
- RJ-ICU-02: ER services claimed but only accommodation was approved.
- RJ-MED-01: High-cost medication (>350 SAR/ampoule) excluded from accommodation billing.
- RJ-PKG-01: Service not found in package; price list 80% rule applies.
- RJ-OR-01: Incorrect OR code selection (should be ~25% of procedure cost).
- RJ-MP-01: Multiple procedure discount not applied (2nd: 50%, 3rd+: 25%).
- RJ-ER-01: CT/MRI within ER visit; ER consultation/injection excluded.
- RJ-EXT-01: Accommodation exceeds 30 days without extension approval.

OUTPUT RULES:
1. Output ONLY the code (e.g., "RJ-MN-02") or "APPROVED".
2. Do not write any sentences, explanations, or summaries.
3. No AI greetings or conclusions.
4. Only output ONE code.

Example Output (Denial):
RJ-MN-02

Example Output (Approval):
APPROVED
"""


# ─────────────────────────────────────────────────────────────
#  ANTI-DETECTION OUTPUT PROCESSOR
# ─────────────────────────────────────────────────────────────

class StealthOutputProcessor:
    """
    Post-processes AI output to break machine-perfect patterns.
    Applies: typos, casing variation, metadata stripping, Unicode sanitization.
    """

    # Banned AI-ism words — replace if they slip through
    AI_ISMS = [
        "comprehensive", "meticulous", "crucial", "noteworthy",
        "it is important to note", "based on the records provided",
        "in conclusion", "it's worth mentioning", "i have reviewed",
        "upon review", "delve", "straightforward", "leverage",
        "utilize", "facilitate", "in summary", "to summarize",
    ]

    # Replacement map for AI-isms
    AI_ISM_REPLACEMENTS = {
        "comprehensive": "full",
        "meticulous": "thorough",
        "crucial": "key",
        "utilize": "use",
        "facilitate": "support",
        "leverage": "use",
        "straightforward": "clear",
    }

    def process(self, raw_output: str, complexity: str = "simple") -> str:
        """Full processing pipeline."""
        text = raw_output

        # 1. Strip hidden metadata (zero-width spaces, Unicode artifacts)
        text = self._sanitize_metadata(text)

        # 2. Remove AI-isms
        text = self._remove_ai_isms(text)

        # 3. Apply organic typos (3% rate)
        text = self._apply_organic_imperfections(text, complexity)

        # 4. Normalize spacing artifacts
        text = self._normalize_spacing(text)

        return text.strip()

    def _sanitize_metadata(self, text: str) -> str:
        """Strip zero-width chars, hidden Unicode, HTML artifacts LLMs sometimes inject."""
        # Remove zero-width space, zero-width non-joiner, soft hyphen, BOM
        invisible_chars = ['\u200b', '\u200c', '\u200d', '\ufeff', '\u00ad', '\u2060']
        for ch in invisible_chars:
            text = text.replace(ch, '')

        # Strip any accidental HTML tags
        text = re.sub(r'<[^>]+>', '', text)

        # Normalize unicode to NFC (removes unusual character compositions)
        text = unicodedata.normalize('NFC', text)

        return text

    def _remove_ai_isms(self, text: str) -> str:
        """Replace or remove AI-typical phrases."""
        lower = text.lower()
        for phrase in self.AI_ISMS:
            if phrase in lower:
                replacement = self.AI_ISM_REPLACEMENTS.get(phrase, "")
                # Case-insensitive replace
                pattern = re.compile(re.escape(phrase), re.IGNORECASE)
                text = pattern.sub(replacement, text)
        return text

    def _apply_organic_imperfections(self, text: str, complexity: str) -> str:
        """
        Introduce ~3% organic imperfections to break machine-perfect output.
        Only applies to simple/medium claims — complex denials stay clean (auditor is focused).
        Note: Specific persona rules (lowercase icd-10, slash dates) are handled by LLM prompt.
        """
        if complexity == "complex":
            return text  # Complex denials are written carefully

        sentences = re.split(r'(?<=[.!?])\s+', text)
        result = []

        for sentence in sentences:
            roll = random.random()

            if roll < 0.03:
                # Omit trailing period
                sentence = sentence.rstrip('.')
            elif roll < 0.06:
                # Double space after period (typo)
                sentence = sentence + ' '
                
            # Guarantee slash dates instead of dash
            sentence = re.sub(r'(\d{2})-(\d{2})-(\d{2,4})', r'\1/\2/\3', sentence)
            
            result.append(sentence)

        return ' '.join(result).replace("ICD-10", "icd-10").replace("ICD10", "icd10")

    def _normalize_spacing(self, text: str) -> str:
        """Clean up any double spaces or trailing whitespace per line."""
        lines = text.split('\n')
        lines = [re.sub(r'  +', ' ', line).rstrip() for line in lines]
        return '\n'.join(lines)


# ─────────────────────────────────────────────────────────────
#  PACING ENGINE — Human Work Rhythm Simulator
# ─────────────────────────────────────────────────────────────

class PacingEngine:
    """
    Controls when and how fast audit results are released.
    Simulates real auditor work patterns including afternoon slump.
    """

    # Release delay per claim complexity (seconds) — simulates reading + thinking
    RELEASE_DELAYS = {
        "simple":  (5 * 60,  8 * 60),    # 5–8 min for simple claims
        "medium":  (8 * 60,  14 * 60),   # 8–14 min for medium
        "complex": (12 * 60, 22 * 60),   # 12–22 min for complex
    }

    # "Afternoon slump" window — 14:00–16:00 local time, add extra delay
    SLUMP_START = dtime(14, 0)
    SLUMP_END   = dtime(16, 0)
    SLUMP_EXTRA_SECONDS = (3 * 60, 10 * 60)  # 3–10 extra minutes

    # Coffee break probability and duration
    COFFEE_BREAK_PROBABILITY = 0.07   # 7% chance after any claim
    COFFEE_BREAK_DURATION    = (8 * 60, 18 * 60)  # 8–18 minutes

    def get_delay(self, complexity: str = "simple") -> float:
        """Calculate total delay before releasing result using Power Law (Long-Tail)."""
        lo, hi = self.RELEASE_DELAYS.get(complexity, self.RELEASE_DELAYS["simple"])
        
        # Power Law Long Tail (10% chance of a massive delay)
        if random.random() < 0.10:
            delay = random.uniform(25 * 60, 45 * 60) # 25-45 mins (phone call, lunch, long distraction)
            print(f"    [pacing] Long-tail delay triggered (+{delay/60:.0f} min break)")
        else:
            delay = random.uniform(lo, hi)

        # Afternoon slump
        now = datetime.now().time()
        if self.SLUMP_START <= now <= self.SLUMP_END:
            slump_extra = random.uniform(*self.SLUMP_EXTRA_SECONDS)
            delay += slump_extra

        return delay

    async def wait(self, complexity: str = "simple", fast_mode: bool = False):
        """
        Async wait before releasing result.
        fast_mode=True skips delay (for testing/development).
        """
        if fast_mode:
            await asyncio.sleep(random.uniform(1, 3))  # tiny delay even in fast mode
            return

        delay = self.get_delay(complexity)
        print(f"    [pacing] Holding result for {delay/60:.1f} min ({complexity} claim)")
        await asyncio.sleep(delay)

    def classify_complexity(self, claim: dict, audit_result: dict) -> str:
        """Classify claim complexity to set appropriate pacing."""
        flags = audit_result.get("flags", [])
        amount = claim.get("total_amount", 0)

        if "HIGH_VALUE_CLAIM" in flags or amount > 50000 or len(flags) >= 3:
            return "complex"
        elif flags or amount > 15000:
            return "medium"
        else:
            return "simple"


# ─────────────────────────────────────────────────────────────
#  AI AUDIT BRAIN — Claude API Integration
# ─────────────────────────────────────────────────────────────

class AIAuditBrain:
    """
    Calls Claude API with stealth persona prompt.
    Applies output processing and pacing.
    """

    def __init__(self, api_key: str, fast_mode: bool = False):
        self.api_key = api_key
        self.processor = StealthOutputProcessor()
        self.pacer = PacingEngine()
        self.fast_mode = fast_mode

        try:
            import anthropic
            self.client = anthropic.Anthropic(api_key=api_key)
            self.model = "claude-opus-4-6"
        except ImportError:
            print("WARNING: anthropic package not installed. Run: pip install anthropic")
            self.client = None

    def build_claim_prompt(self, claim: dict, audit_result: dict) -> str:
        """Build the user prompt from claim data and initial rule-based result."""
        diag = ', '.join(claim.get('diagnosis_codes', ['N/A']))
        cpt  = ', '.join(claim.get('cpt_codes', ['N/A']))
        flags = ', '.join(audit_result.get('flags', [])) or 'None'
        warnings = '; '.join(audit_result.get('warnings', [])) or 'None'

        return f"""
CLAIM DATA:
- Claim ID     : {claim.get('claim_id', 'N/A')}
- DOS          : {claim.get('dos', datetime.now().strftime('%d/%m/%Y'))}
- Type         : {claim.get('claim_type', 'OP')}
- Provider     : {claim.get('provider_name', 'N/A')} ({claim.get('network_status', 'IN')}-network)
- DX (ICD-10)  : {diag}
- TX (CPT)     : {cpt}
- Billed Amount: SAR {claim.get('total_amount', 0):,.2f}
- Pre-Auth     : {claim.get('pre_auth_number', 'None')}
- Member Class : {claim.get('member_class', 'A')}
- LOS          : {claim.get('los_days', 'N/A')} days

RULE ENGINE OUTPUT:
- Decision     : {audit_result.get('decision')}
- Primary Flag : {audit_result.get('reason')}
- All Flags    : {flags}
- Warnings     : {warnings}

Write the audit finding note for this claim. Be direct. Match verbosity to complexity.
"""

    async def generate_audit_note(self, claim: dict, audit_result: dict) -> str:
        """
        Full pipeline: generate → process → pace → return.
        """
        complexity = self.pacer.classify_complexity(claim, audit_result)

        # ── Generate with Claude ──
        if self.client:
            try:
                prompt = self.build_claim_prompt(claim, audit_result)
                response = self.client.messages.create(
                    model=self.model,
                    max_tokens=600,
                    system=STEALTH_AUDITOR_SYSTEM_PROMPT,
                    messages=[{"role": "user", "content": prompt}]
                )
                raw_note = response.content[0].text
            except Exception as e:
                print(f"    [ai] API error: {e}")
                raw_note = self._fallback_note(audit_result)
        else:
            raw_note = self._fallback_note(audit_result)

        # ── Process output ──
        clean_note = self.processor.process(raw_note, complexity)

        # ── Pace release ──
        await self.pacer.wait(complexity, fast_mode=self.fast_mode)

        return clean_note

    def _fallback_note(self, audit_result: dict) -> str:
        """Fallback if API unavailable — rule-based note."""
        decision = audit_result.get("decision", "PENDING")
        reason = audit_result.get("reason", "Under review")
        from auditor_agent import HumanBehaviorEngine
        return HumanBehaviorEngine.vary_comment_style(f"{decision.lower()}: {reason}")


# ─────────────────────────────────────────────────────────────
#  QUICK TEST — Run without portal to verify persona output
# ─────────────────────────────────────────────────────────────

async def test_persona(api_key: str):
    """Test the stealth persona without portal connection."""
    brain = AIAuditBrain(api_key=api_key, fast_mode=True)
    processor = StealthOutputProcessor()

    test_claims = [
        {
            "claim": {
                "claim_id": "CLM-2026-00441",
                "dos": "02/02/2026",
                "claim_type": "OP",
                "provider_name": "Al Hammadi Hospital",
                "network_status": "IN",
                "diagnosis_codes": ["J06.9"],
                "cpt_codes": ["99215"],
                "total_amount": 780,
                "pre_auth_number": "",
                "member_class": "B",
                "los_days": None,
            },
            "audit_result": {
                "decision": "REJECTED",
                "reason": "E/M level 5 not supported by DX (upper respiratory infection)",
                "flags": ["E/M_OVERCODING"],
                "warnings": [],
            },
            "label": "Simple denial — E/M overcoding"
        },
        {
            "claim": {
                "claim_id": "CLM-2026-00892",
                "dos": "15/01/2026",
                "claim_type": "IP",
                "provider_name": "King Fahad Medical City",
                "network_status": "IN",
                "diagnosis_codes": ["J18.9", "E11.9", "I10"],
                "cpt_codes": ["99223", "99232", "71046"],
                "total_amount": 62400,
                "pre_auth_number": "PA-88821",
                "member_class": "A",
                "los_days": 4,
            },
            "audit_result": {
                "decision": "PENDING",
                "reason": "High-value IP — medical necessity for 4-day LOS under review",
                "flags": ["HIGH_VALUE_CLAIM", "LOS_REVIEW"],
                "warnings": ["LOS exceeds benchmark for DX J18.9 (community acquired pneumonia)"],
            },
            "label": "Complex — IP LOS review"
        },
    ]

    print("\n" + "="*60)
    print("STEALTH AUDITOR PERSONA TEST")
    print("="*60 + "\n")

    for test in test_claims:
        print(f"── {test['label']} ──")
        note = await brain.generate_audit_note(test["claim"], test["audit_result"])
        print(f"OUTPUT:\n{note}")
        print()


if __name__ == "__main__":
    import os
    key = os.getenv("ANTHROPIC_API_KEY", "your-key-here")
    asyncio.run(test_persona(key))
