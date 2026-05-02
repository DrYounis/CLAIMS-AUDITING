"""
CCHI Claims Auditor — Full System Runner
Integrates: Portal Automation + CCHI Rules Engine + Stealth AI Brain
"""

import asyncio
import os
from auditor_agent import ClaimsPortalAutomation
from stealth_brain import AIAuditBrain
from config import PORTAL_CONFIG


class FullAuditSystem:
    """
    Complete pipeline:
    Portal → Extract Claim → CCHI Rules Engine → AI Stealth Brain → Finalize on Portal
    """

    def __init__(self, fast_mode: bool = False):
        self.portal = ClaimsPortalAutomation(portal_config=PORTAL_CONFIG)
        self.brain = AIAuditBrain(
            api_key=os.getenv("ANTHROPIC_API_KEY", "your-key-here"),
            fast_mode=fast_mode
        )

    async def run(self, max_claims: int = 50):
        await self.portal.launch()
        await self.portal.login()
        await self.portal.navigate_to_claims_queue()

        processed = 0
        while processed < max_claims:
            try:
                next_btn = await self.portal.page.query_selector(
                    PORTAL_CONFIG["selectors"]["next_claim"]
                )
                if not next_btn:
                    print("Queue empty.")
                    break

                await self.portal.behavior.human_click(
                    self.portal.page, PORTAL_CONFIG["selectors"]["next_claim"]
                )
                await self.portal.behavior.human_delay("normal_read")

                claim = await self.portal.extract_claim_data()
                audit_result = self.portal.policy_engine.audit_claim(claim)
                ai_note = await self.brain.generate_audit_note(claim, audit_result)
                audit_result["reason"] = ai_note

                await self.portal.finalize_claim(audit_result, claim)
                processed += 1

            except Exception as e:
                print(f"Error: {e}")
                await self.portal.behavior.human_delay("normal_read")

        self.portal._print_session_summary()
        await self.portal.close()


async def run_full():
    system = FullAuditSystem(fast_mode=False)
    await system.run(max_claims=10)

async def run_test_persona():
    from stealth_brain import test_persona
    await test_persona(os.getenv("ANTHROPIC_API_KEY", "your-key-here"))

async def run_fast():
    system = FullAuditSystem(fast_mode=True)
    await system.run(max_claims=5)


if __name__ == "__main__":
    import sys
    mode = sys.argv[1] if len(sys.argv) > 1 else "full"
    modes = {"full": run_full, "test": run_test_persona, "fast": run_fast}
    if mode not in modes:
        print("Usage: python run.py [full|test|fast]")
    else:
        asyncio.run(modes[mode]())
